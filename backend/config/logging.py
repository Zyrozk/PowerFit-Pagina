import logging
import traceback


class SafeExceptionFormatter(logging.Formatter):
    def format(self, record):
        encabezado = f"{record.levelname} {record.name}: error interno"
        if record.exc_info and record.exc_info[0]:
            return encabezado + "\n" + self.formatException(record.exc_info)
        return encabezado

    def formatException(self, exc_info):
        exception_type, error, traceback_object = exc_info
        frames = traceback.extract_tb(traceback_object)
        stack = "".join(
            f'  File "{frame.filename.rsplit("/", 1)[-1].rsplit(chr(92), 1)[-1]}", '
            f"line {frame.lineno}, in {frame.name}\n"
            for frame in frames
        )
        codigo = getattr(error, "sqlstate", None) or getattr(error.__cause__, "sqlstate", None)
        sufijo = f" SQLSTATE={codigo}" if isinstance(codigo, str) and len(codigo) == 5 and codigo.isascii() and codigo.isalnum() else ""
        return f"{stack}{exception_type.__name__}{sufijo}: [message redacted]"
