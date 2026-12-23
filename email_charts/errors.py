"""Every way a run can stop, and the exit status each one gives the shell."""

EXIT_OK = 0
EXIT_PARTIAL = 1  # some items failed; the next run tries them again
EXIT_USAGE = 2  # the command line or config.toml is wrong
EXIT_SETUP = 3  # sign-in, consent or Claude Code needs attention
EXIT_LATER = 4  # usage limit, or a service that keeps failing: run again later
EXIT_WORKSPACE = 5  # the workspace is locked, damaged or belongs to another account
EXIT_INTERRUPTED = 130


class ToolError(Exception):
    """A problem worth explaining to the user in one line, never with email content in it."""

    exit_code = EXIT_PARTIAL


class ConfigError(ToolError):
    exit_code = EXIT_USAGE


class StopRun(ToolError):
    """Nothing after this can work, so the whole run stops."""


class SignInError(StopRun):
    exit_code = EXIT_SETUP


class ConsentError(StopRun):
    exit_code = EXIT_SETUP


class IsolationError(StopRun):
    """Claude Code did not start in the locked-down state this tool requires."""

    exit_code = EXIT_SETUP


class LimitError(StopRun):
    exit_code = EXIT_LATER


class ServiceError(StopRun):
    """Several requests in a row failed: a service problem, not a problem with one item."""

    exit_code = EXIT_LATER


class WorkspaceError(StopRun):
    exit_code = EXIT_WORKSPACE


class ReaderError(ToolError):
    """One request failed; worth trying again."""


class InvalidAnswer(ReaderError):
    """Claude answered, but not with something that can be trusted as an answer."""
