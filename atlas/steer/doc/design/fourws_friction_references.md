> **調査参考**
> 公開実装と当時のモデル・FWの比較。現在の2ステアの定数や保護仕様は[現行FW仕様](../fw_spec.md)を参照。

# 4WS公開コードと摩擦制約の見直し
調査日: 2026-09-13。今回は参照調査であり、制御・物理モデルは変更していない。

## 国内の公開例
### 茨城高専 NITIC-Robot-Club / nhk2025b_ros2
- リポジトリ: https://github.com/NITIC-Robot-Club/nhk2025b_ros2
- 操舵計算: https://github.com/NITIC-Robot-Club/nhk2025b_ros2/blob/main/src/control/nhk2025b_swerve_calculator/src/swerve_calculator.cpp
- シミュレーション: https://github.com/NITIC-Robot-Club/nhk2025b_ros2/blob/main/src/simulation/nhk2025b_simulation/src/simulation.cpp

実コードを確認。操舵計算は10 ms周期で、各輪の接地点速度(vx−ωy, vy＋ωx)から角度とrpmを求める。
シミュレーターは輪指令から最小二乗で車体速度を復元し、100 ms周期で姿勢・位置を積分する。
確認したこのシミュレーターには接地荷重・タイヤ摩擦・トルク飽和の動力学モデルはない。
入出力や運動学の参考になるが、高速旋回限界の基準には使えない。
リポジトリ名だけからNHK学生大会の実戦採用を断定しない。

### 香川高専高松 UdonLibrary
- 公式説明: https://udonrobo.github.io/UdonLibrary/
- 独立ステア最適化: https://udonrobo.github.io/UdonLibrary/md_docs_2Algorithm_2SteerOptimizer.html
- ソース: https://github.com/udonrobo/UdonLibrary/blob/main/src/Udon/Algorithm/SteerOptimizer.hpp

操舵角の最適化を公開したC++ライブラリ。摩擦限界シミュレーターではない。
コード転用時はGPL-2.0を確認する。

## 摩擦モデルの補助資料（国内ロボコンではない）
### FRC Maple-Sim
- 実装: https://github.com/Shenzhen-Robotics-Alliance/maple-sim/blob/main/project/src/main/java/org/ironmaple/simulation/drivesims/SwerveDriveSimulation.java
- API: https://shenzhen-robotics-alliance.github.io/maple-sim/javadocs/org/ironmaple/simulation/drivesims/SwerveDriveSimulation.html
- 各輪モデル改善提案: https://github.com/Shenzhen-Robotics-Alliance/maple-sim/issues/96

モーター推進力、車体の摩擦力、旋回時の向心力を扱う公開実装。
ただし車体全体の摩擦近似を使い、各輪ごとのモデル改善提案が公開されている。
本機の荷重移動・各輪の最大能力配分の正解としてそのまま採用するものではない。

縦横の複合スリップの参照:
https://www.mathworks.com/help/vdynblks/ref/combinedslipwheel2dof.html

## 移動前のコードの確認結果
Tool/simulation/chassis_sim/core.py:
- _solve_contacts は既に接地縦力と横力を分離し、摩擦円を適用している。
- _scale_is_feasible は力の車輪前後成分だけをモーター能力と比較している。
  横力を丸ごとモーター出力に算入しているわけではない。
- command.acceleration_limit が指定された場合、並進の物理加速度ベクトル全体を一律に縮小する。
  SSLプロファイルは3 m/s²を指定するため、向心加速度にもこの仮上限が掛かる。
- さらに並進・角加速度の全成分を共通scaleで縮める。
  円弧維持に必要な成分と追加加速を別に配分していない。
- 力の配分は荷重比例の二次目的を最小化した1つの候補のみ。
  その候補が輪ごとの制約を超えたとき、別の実現可能な配分を探索していない。
これらは性能を抑える可能性があるが、影響量は円弧試験による検証が必要。

## 見直し案
- 接線方向の加減速要求と、曲率による法線方向加速度 v²/R を区別する。
- モーターの速度・トルク制約は各輪の駆動に適用する。
- 各輪の接地力は Fx²＋Fy² ≤ (μN)² を維持する。縦横にそれぞれμNを独立許可しない。
- 車体の合力・ヨーモーメントを満たす範囲で、各輪の縦横力を配分する。
- 横力は受動的な接触反力であり、自由なアクチュエーターとして命令しない。
  実操舵角・接地点速度との整合を物理モデルで確認する。
- 円弧維持に必要な横力を確保して残りの摩擦・駆動余裕で加速する。
  維持不能なら速度または曲率を下げる。
- 世界座標の物理計算では遠心力を別途加算しない。接触力が向心加速度を生む。
- 固定半径の定速円、円弧中加速、低摩擦、駆動力の小さい高速域を評価する。
  半径・速度・接線/法線加速度・各輪縦横力・電力・制限理由を保存する。

等方的摩擦円の質点近似では a_t²＋(v²/R)² ≤ (μg)²。
本機の仮定 μg=6 m/s²、R=1 mなら、4 m/s²の向心加速度（v=2 m/s）時に
摩擦だけから許される接線加速度は√(36−16)=約4.47 m/s²。
向心加速度が6 m/s²に達したら、追加加速の摩擦余裕はない。
これは単純化した上限であり、荷重移動・姿勢旋回・モーター能力は別途考慮する。

## 追加調査: 操舵の回転範囲
- NITICのswerve_calculator.cppはatan2による±π角を出力する。有限回転端、連続角管理、駆動反転はこの計算部にはない。実機構の無限回転可否は未確認。
- UdonLibraryのSteerModuleOptimizerはWrapAngleで周回を連続化し、90°より大きい角度差を180°変更＋駆動反転で短縮する。無限回転を明示した実装で、ケーブルねじれや機械端の上限を扱わない。
- Maple-SimのSelfControlledSwerveDriveSimulationはenableContinuousInput(-π,π)とSwerveModuleState.optimizeを使う。確認した標準操舵モデルは有限機械端を設けない。
  https://github.com/Shenzhen-Robotics-Alliance/maple-sim/blob/main/project/src/main/java/org/ironmaple/simulation/drivesims/SelfControlledSwerveDriveSimulation.java
- 本機は±370°の有限連続角から等価角と駆動反転の候補を選択する。周期角の最短経路だけを移植すると機械端を越え得るので、現行の範囲内候補選択を維持する。

追加変更: 固定並進加速度制約を解除し、摩擦係数の既定値を0.8へ変更した。
上記の旧3 m/s²・μg=6の記述は変更前の調査記録。
各輪荷重移動は既存の準静的計算を維持し、釣り合いと方向を追加テストした。
