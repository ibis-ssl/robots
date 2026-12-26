# 機体シミュレーター実装設計

> これは移動前の記録です。2026-12-17に4WS_MainFWからシミュレーターを削除しました。

2026-09-13。ステアリングFW開発用のオフラインPCツール。実機への通信は行わない。
機体姿勢は真値を使用する。公開値と仮定値の出典は [M2006/C610調査](m2006_c610_reference.md)。

## 責務とファイル

- `Tool/simulation/chassis_sim/core.py`: 設定、状態、逆運動学、上位制御、操舵モデル、駆動モデル、接地力と剛体積分。GUI・時計・ファイルに依存しない。
- `Tool/simulation/chassis_sim/scenarios.py`: 時刻から指令を作る再現可能な試験シナリオ。
- `Tool/simulation/chassis_sim/recording.py`: 設定、入力、100 Hz/1 kHzテレメトリ、イベント、結果の保存。
- `Tool/simulation/chassis_sim/gui.py`: Tkinter/Matplotlibによる操作、機体/フィールド表示、グラフ、設定、ログ再生。
- `Tool/simulation/chassis_sim/rendering.py`: 描画要素の再利用、背景キャッシュ、軸/リサイズ時の再描画。
- `Tool/simulation/chassis_sim/mouse_pad.py`: マウス位置から方向・速度を求める操作パッド。
- `Tool/simulation/chassis_sim/recorded_profiles.py`: SSL実試合CSVの検証、ゼロ次ホールド再生、機体指令への変換。
- `Tool/simulation/chassis_sim/profile_data/`: 元ログから独立して再生できる実試合プロファイルと由来情報。
- `Tool/simulation/extract_ssl_profiles.py`: 圧縮MCAPから選定区間を抽出し、初期姿勢基準へ正規化する生成ツール。
- `Tool/simulation/chassis_sim.py`: 共通エントリーポイント。引数なしでGUI、`--headless`でCLI。
- `tests/test_chassis_sim.py`: 解析解、制約、決定性、数値収束、ログのテスト。
- `Tool/simulation/requirements-chassis-sim.txt`: NumPy、Matplotlib。

## 共通API（実装担当間の契約）

`core.py` は `Config`, `Command`, `Simulator`, `inverse_kinematics`, `select_angle` を公開する。

- `Config` はdataclass。`to_dict()`, `from_dict(dict)`（未知キー/不正値はValueError）、`validate()`。
- 設定名: `mass=2.0`, `cg_x=0.0`, `cg_y=0.0`, `cg_height=0.04`, `yaw_inertia=0.0081`, `contact_radius=0.067`, `wheel_radius=0.009`, `drive_ratio=3.3`, `mu=0.8`, `voltage=22.2`, `motor_kt=0.005`, `drive_efficiency=1.0`, `current_limit=10.0`, `motor_no_load_rpm_24v=18000.0`, `wheel_inertia=3e-6`, `steering_counts_per_turn=387286.0`, `steering_motor_rpm=30000.0`, `steering_limit_deg=370.0`, `steering_tau=0.04`, `angle_hysteresis_deg=5.0`, `velocity_response=0.01`, `wheel_kp=40.0`, `wheel_ki=5.0`, `dt=0.001`, `control_period=0.01`, `contact_iterations=12`。
- 慣性は車輪軸換算。トルク定数、効率、回転慣性、操舵時定数、PIゲイン、高速出力近似はモデル仮定。パラメーター欄にこの区別を表示する。
- `Command(vx=0.0, vy=0.0, omega=0.0, frame='body', target_yaw=None, acceleration_limit=None, angular_velocity_limit=None)`。SI単位、frameはbody/world。target_yaw指定時はomegaを直接指定せず機体側で生成する。
- `Simulator(config=None)`、`reset()`、`step(command)` はdtだけ進め、`snapshot()` は下記辞書を返す。`step`もsnapshotを返す。`time`を公開。
- `snapshot`: `time,x,y,yaw,vx,vy,omega,body_vx,body_vy,ax,ay,alpha,command_vx,command_vy,command_omega,target_vx,target_vy,target_omega,accel_scale,status,limits,wheels`。vx/vyとax/ayは世界座標、指令/targetは車体系。yawは連続角、statusはrunning/model_invalid、limitsは文字列list。
- wheelsは **FL, FR, RL, RR** の順の4辞書。各輪に `name,x,y,angle,target_angle,speed,target_speed,motor_rpm,current,torque,normal_force,force_long,force_lat,slip_long,slip_lat,friction_usage,limits`。x/yは車体中心基準の固定位置、speedは符号付き周速度[m/s]、torqueは車輪軸[N m]、angleは連続rad。
- `inverse_kinematics(vx,vy,omega,positions)` は[(angle,signed_speed)]。`select_angle(angle,speed,current,previous,limit,hysteresis)` は(angle,speed)。previousは前回目標角、limit/hysteresisはrad。
- scenarios: `SCENARIOS` は名前→日本語説明のdict、`command_at(name,t)` はCommand。名前はidle, forward, lateral, diagonal, spin, circle, direction_change, reversal, combined, steering_boundary, acceleration。
- recording: `Recorder(config, scenario='manual', root=None, detailed=False)`、`record(command,snapshot)`、`finish()` はresult dict、`directory`はPath。`load_replay(directory)` は(config dict, snapshots list)。
- GUI: `launch()`。CLIは--headless --scenario --duration --config --log-root --detailed、--replay（GUI）を受け付ける。

## 制御と物理

車体系x前/y左、yaw反時計回り。世界位置と速度は重心(CG)の状態。指令もCG速度で、座標変換は真の姿勢を使用。
輪位置はa=contact_radius/sqrt(2)としてFL(+a,+a), FR(+a,-a), RL(-a,+a), RR(-a,-a)。重心オフセット時は力のモーメント腕を重心から取る。

1. 10 msごとに `(ユーザー指令速度-現在の参照速度)/max(velocity_response,control_period)` から要求並進・旋回加速度を作る。実速度誤差を参照速度へ積分しない。並進は物理的加速度として評価し、車体座標の回転による項を考慮する。追従フィードバックは各輪PIが担当する。velocity_responseの既定値は制御周期と同じ10 msとし、実現可能なプロファイルへ余分な一次遅れを加えない。
   固定の並進加速度上限は設けない。acceleration_limitは旧ログのメタデータとしてのみ受理する。`target_yaw` 指定時はOrionメイン基板FWの `thetaControl()` と同じ停止可能速度、1°不感帯、10°低加速範囲、立ち上がり角加速度制限からomega目標を生成する。
2. 要求加速度の共通倍率を二分探索（固定16回、0..1）。候補加速度で準静的荷重を再計算し、要求合力/旋回モーメントを満たす `sum(|Fi|²/Ni)` 最小の荷重比例配分から摩擦円と駆動可能力を評価する。評価時の操舵方向は要求加速度で作った試行速度の目標角に固定。最大化はこの配分モデル内の倍率であり、全操舵経路の大域最適化ではない。実現不能なら倍率0、理由を記録。
3. 制限後速度の逆運動学。輪速度上限は全輪共通倍率で縮小。ゼロ速度では角度保持。θ+2πkとθ+π+2πkを許容区間から列挙し現在角から最短選択。候補変更はヒステリシス付き。
4. 操舵は一次遅れを指数離散化した角度追従をモーター換算速度上限でclip、許容角を超えない。駆動目標は操舵誤差cosで補償。
5. 1 ms速度PI（周速度誤差、積分アンチワインドアップ）→電流。モーターrpmと同方向に加速する電流は無負荷速度へ近づくほど線形に上限低下。逆方向制動は許可。無負荷rpmは電圧比例の仮定。C610±10 Aと、推定荷重による摩擦相当電流も制限。
6. 駆動トルクで車輪角速度を更新。各輪接地点と車輪の相対速度から、剛体/車輪の有効質量を使って接触インパルスを逐次解く。輪ごとに縦横2Dインパルスを摩擦円 `|J|<=mu*N*dt` に射影し、車体と車輪に反力を適用。12反復。射影と異方的有効質量の組合せでエネルギーが増加する更新は縮小する。剛性の大きいばねタイヤモデルの不安定性を避け、操舵中の横滑りも残す。
7. 車体の世界位置と連続yawを半陰的Eulerで積分。横滑り速度/摩擦利用率を出力。荷重は前ステップの実加速度を使用。

荷重は sum(N)=mg, sum(x*N)=mg*cg_x-m*h*ax_body, sum(y*N)=mg*cg_y-m*h*ay_body の拘束下で非負の最小ノルム解。負荷が抜けた輪はactive setから外し再計算。支持多角形外で解がなければmodel_invalidとして計算を止め、無理に正荷重へclipして続行しない。

## GUI・実行・記録

Tkinterメインスレッドで機体描画最大30 Hz、グラフ/表最大10 Hz。計算は壁時計に合わせて固定dtを複数実行し、遅れてもdtを飛ばさない。1イベントの計算予算は6 ms、次イベントは4 ms後に予約。GUI速度0.1/1/5倍、CLIは待ちなし。
表示用状態は100 Hzに間引き、履歴約1,000点/10秒、軌跡最大6,000点に制限する。記録は間引き前の状態を使用。描画要素と背景を再利用し、軸範囲・表示種別・リサイズ・設定変更時に背景を更新する。Tkイベント処理の再入を避けるため描画中にflush_eventsを呼ばない。
マウスパッドは上=+vx、左=+vy、半径に比例する速度。円外は操作上限で制限。左ドラッグ/クリックで更新、リリースで保持、右クリックで並進0（旋回は保持）。現在のbody/world座標系に従い数値入力と同期、シナリオと再生中は無効。操作上限は物理的な駆動速度上限とは独立。

左に指令/試験選択/開始/一時停止/1ステップ/停止指令/リセット/設定保存読込/ログ再生。中央に世界座標の軌跡と車体拡大（目標破線・実線、速度/力矢印、輪名）。右または下に各輪表と直近10秒の時系列（選択:車体速度/操舵角/駆動速度/電流）。各制限の理由を日本語表示。
物理設定は停止中に編集し適用時reset。再生中は計算せず記録を表示、指令編集を無効化。シミュレーション停止と目標速度0への停止指令を分ける。

ログは `Script/log/chassis_sim/<日時>/config.json,commands.jsonl,telemetry.csv,result.json`。snapshotのwheelsはCSVでは輪名prefixで平坦化。configに設定/シナリオ/ログ周期/モデル版、commandsに入力変更と制限/status変更を時刻付き記録。通常100 Hz、詳細1 kHz。最後の状態も必ず保存。resultには完了/モデル範囲外、最大誤差・速度・電流・摩擦利用率・制約違反件数を保存。完走と追従性能合格を混同しない。

## 検証と実装順序

1. 本設計と契約を作成（親）。
2. core（Sol medium）、GUI（Sol medium）、独立の解析/制約テスト（Sol medium）を分担。親はシナリオ、CLI、記録、統合を実装。
3. 運動学の独立解析解、力→加速度、摩擦散逸、回転方向、ゼロ保持、操舵端/ヒステリシス、電流/摩擦/速度制限、支持範囲、決定性、dt半減の収束、GUI/CLI同一コア、ログ再生を検証。
4. 全シナリオをCLIで走らせる。GUIを起動し操作とCanvas/グラフ描画を実際に確認する。数値が破綻する場合は物理/制御を直し、入力を弱くして隠さない。
5. 使い方と仮定を利用者向け文書にまとめる。FW/実機への操作は実施しない。
