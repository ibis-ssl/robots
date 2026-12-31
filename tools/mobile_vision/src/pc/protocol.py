"""Wire fields written by Vision.packet. No generated code or protoc needed.

Only the single-camera yellow robot subset is sent. Source is encoded as
a varint, compatible with the SSL source enum. Use a private descriptor pool
to avoid collisions with an application's full SSL schema.
"""

from google.protobuf import descriptor_pb2 as pb
from google.protobuf import descriptor_pool, message_factory


def _packet_type():
    schema = pb.FileDescriptorProto(name="mobile_vision.proto", syntax="proto2")
    field = pb.FieldDescriptorProto
    robot = schema.message_type.add(name="Robot")
    for number, name in enumerate(
        (
            "confidence",
            "robot_id",
            "x",
            "y",
            "orientation",
            "pixel_x",
            "pixel_y",
            "height",
        ),
        1,
    ):
        dtype = field.TYPE_UINT32 if name == "robot_id" else field.TYPE_FLOAT
        robot.field.add(
            name=name, number=number, label=field.LABEL_REQUIRED, type=dtype
        )

    frame = schema.message_type.add(name="Frame")
    for number, name in enumerate(
        ("frame_number", "t_capture", "t_sent", "camera_id"), 1
    ):
        dtype = field.TYPE_DOUBLE if number in (2, 3) else field.TYPE_UINT32
        frame.field.add(
            name=name, number=number, label=field.LABEL_REQUIRED, type=dtype
        )
    frame.field.add(
        name="robots_yellow",
        number=6,
        label=field.LABEL_REPEATED,
        type=field.TYPE_MESSAGE,
        type_name=".Robot",
    )

    packet = schema.message_type.add(name="Packet")
    packet.field.add(
        name="detection",
        number=1,
        label=field.LABEL_REQUIRED,
        type=field.TYPE_MESSAGE,
        type_name=".Frame",
    )
    packet.field.add(
        name="source", number=3, label=field.LABEL_OPTIONAL, type=field.TYPE_UINT32
    )
    pool = descriptor_pool.DescriptorPool()
    pool.Add(schema)
    return message_factory.GetMessageClass(pool.FindMessageTypeByName("Packet"))


Packet = _packet_type()
