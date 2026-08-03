from rig_builder import RigBuilder

builder = RigBuilder(rig_dir="./Rigs", layout_mode="compact")

builder.set_meta(
    name="CLEAN TEST V6.2",
    author="Matt",
    color=0,
    tempo=120
)

builder.clear_chain()

builder.add_comp(
    params={
        "Threshold": -30,
        "Attack": 3,
        "Release": 25,
        "Ratio": 4
    }
)

builder.add_overdrive(
    "White Boost",
    params={
        "Gain": 25,
        "Treble": 55,
        "Bass": 50,
        "Volume": 60
    }
)

builder.add_amp(
    preset_name="+93 MS-30",
    model_type="93 MS30",
    params={
        "GainA": 45,
        "Bass": 55,
        "Mid": 60,
        "Treble": 70,
        "Master": 65
    }
)

builder.add_ir(
    ir_value="HR 4x12 Tangerine",
    params={"Mix": 100}
)

builder.add_delay(
    "AIR Delay",
    preset_name="+DEFAULT MONO",
    params={"Mix": 22}
)

builder.add_reverb(
    "AIR Reverb",
    preset_name="+HALL",
    params={
        "Mix": 18,
        "Mode": "Hall",
        "Size": 25,
        "Time": 1.2
    }
)

builder.export("./test_clean_reverb.rig")