"""Atlas: fixed A7Z, camera and cable only. No battery geometry."""

from runpy import run_path

from fit import axis, bounds, check, cq, pivot, ref


def layout():
    return run_path(
        "usb_fold.py",
        init_globals={"mount": (18, 81.7, -72.8, 0), "fold_front": -67.25},
    )


def export(w):
    kit = cq.Assembly(name="L180_fixed_A7Z_accessories")
    kit.add(w["camera"]).add(w["lead"])
    kit.export("L180_fixed_A7Z.step")
    kit.add(w["board"], name="A7Z_TX20U", color=cq.Color("#269774"))
    kit.add(
        ref("sub8").rotate(pivot, axis, 10), name="Dribbler", color=cq.Color("#DC9343")
    )
    kit.add(ref("sub1").Solids()[9], name="Box", color=cq.Color("#798899"))
    kit.export("research/L180_stack.step")


def verify(w):
    cam = w["cam"]
    cable = w["lead"].toCompound()
    kit = cq.Compound.makeCompound([cam, cable])
    print("camera / USB bounds", bounds(cam), bounds(cable))
    for name, s in [
        ("camera", cam),
        ("T2B", cq.Compound.makeCompound(w["parts"][:2])),
        ("strip", cq.Compound.makeCompound(w["parts"][21:])),
    ]:
        print(name, "vs A7Z", check(s, w["board"], 2))
    print("camera / lead", check(cam, cable, 1))
    print("box", check(kit, ref("sub1").Solids()[9], 2))
    dr = ref("sub8")
    print("dribbler", [check(cam, dr.rotate(pivot, axis, i), 3) for i in range(11)])
    for key in (
        "sub3",
        "sub5",
        "sub0",
        "board0",
        "board1",
        "board3",
        "sub15",
        "sub17",
        "sub18",
    ):
        print(key, check(kit, ref(key), 1))


if __name__ == "__main__":
    w = layout()
    export(w)
    verify(w)
