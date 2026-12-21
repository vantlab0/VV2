"""vv2: a voice cloning studio and live-call microphone."""

__version__ = "0.1.0"

try:
    from ._build import BUILD_NUMBER
except ImportError:  # source checkout without a build stamp
    BUILD_NUMBER = 0
