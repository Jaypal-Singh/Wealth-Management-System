import os

COLORS = {
    'DEBUG': '\033[96m',    # Cyan
    'INFO': '\033[94m',     # Blue
    'SUCCESS': '\033[92m',  # Green
    'WARN': '\033[93m',     # Yellow
    'ERROR': '\033[91m',    # Red
    'RESET': '\033[0m'
}

PREFIXES = {
    'DEBUG': '[DEBUG]',
    'INFO': '[INFO]',
    'SUCCESS': '[SUCCESS]',
    'WARN': '[WARN]',
    'ERROR': '[ERROR]'
}

class Logger:
    def __init__(self, context='App'):
        self.context = context

    def _log(self, level, message, *args):
        color = COLORS.get(level, COLORS['INFO'])
        pfx = PREFIXES.get(level, '[INFO]')
        prefix = f"{color}{pfx}  [{self.context}]{COLORS['RESET']}"
        
        msg_str = str(message)
        if args:
            formatted_args = " ".join(str(a) for a in args)
            print(f"{prefix} {msg_str} {formatted_args}")
        else:
            print(f"{prefix} {msg_str}")

    def debug(self, message, *args):
        if os.getenv('LOG_LEVEL') == 'debug':
            self._log('DEBUG', message, *args)

    def info(self, message, *args):
        self._log('INFO', message, *args)

    def success(self, message, *args):
        self._log('SUCCESS', message, *args)

    def warn(self, message, *args):
        self._log('WARN', message, *args)

    def error(self, message, *args):
        self._log('ERROR', message, *args)

def create_logger(context):
    return Logger(context)
