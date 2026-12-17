import json
import logging

from knowledge_platform.observability.logging import (
    JsonFormatter,
    RedactingFilter,
    redact,
    request_id,
)


def test_personal_data_is_redacted() -> None:
    text = "mail jan.jansen@ziek.example.nl, call 06-12345678, bsn 123456782, Bearer abc.def"

    assert redact(text) == "mail [email], call [phone], bsn [number], Bearer [token]"


def test_json_lines_carry_the_request_id() -> None:
    record = logging.LogRecord("kp", logging.INFO, __file__, 1, "user %s", ("a@b.nl",), None)
    request_id.set("req-1")

    RedactingFilter().filter(record)
    line = json.loads(JsonFormatter().format(record))

    assert line["message"] == "user [email]"
    assert line["request_id"] == "req-1"
    assert line["level"] == "INFO"
