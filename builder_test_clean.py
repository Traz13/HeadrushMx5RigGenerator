from rig_builder import RigBuilder

builder = RigBuilder()

builder.add_amp(
    model="93 MS30",
    gain=45,
    bass=55,
    treble=70
)

builder.add_delay(
    time=420,
    feedback=30
)

builder.export("polyphia_clean.rig")