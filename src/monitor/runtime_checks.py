from importlib.util import find_spec

REQUIRED_RUNTIME_PACKAGES = ("torch", "torchvision")


def dependency_report() -> dict[str, bool]:
    return {name: find_spec(name) is not None for name in REQUIRED_RUNTIME_PACKAGES}


def missing_runtime_packages() -> list[str]:
    return [name for name, present in dependency_report().items() if not present]


def ensure_runtime_dependencies() -> None:
    missing = missing_runtime_packages()
    if not missing:
        return
    joined = ", ".join(missing)
    raise RuntimeError(
        "Missing runtime dependencies for the MLX VLM server: "
        f"{joined}. Run `uv sync`, then restart `monitor server start`."
    )
