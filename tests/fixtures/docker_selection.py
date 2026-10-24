"""Only the Docker selection forms exercised by the release command ports."""

from pathlib import Path


def select_context(environment, configuration):
  # Native Docker 29.9.2 gives a host selection precedence over an environment-only context.
  # An explicit --context CLI flag is a different interface, not used by these command ports.
  return "default" if environment.get("DOCKER_HOST") else (
    environment.get("DOCKER_CONTEXT") or configuration.get("currentContext", "default"))


def default_endpoint(environment):
  return environment.get("DOCKER_HOST") or "unix:///var/run/docker.sock"


def host_tls_material(environment):
  directory = Path(environment.get("DOCKER_CERT_PATH") or str(Path(environment["HOME"]) / ".docker"))
  return [name for name in ("ca.pem", "cert.pem", "key.pem") if (directory / name).is_file()]


def select_builder(arguments, environment, current):
  selected = []
  if arguments[:2] == ["buildx", "inspect"]:
    tail = arguments[2:]
    if tail:
      if len(tail) != 1 or not tail[0] or tail[0].startswith("-"):
        raise ValueError("Unsupported inspect selector")
      selected.append(tail[0])
  elif arguments[:2] == ["buildx", "build"] or arguments[:3] == ["buildx", "imagetools", "create"]:
    index = 2 if arguments[1] == "build" else 3
    while index < len(arguments):
      argument = arguments[index]
      if argument == "--builder":
        index += 1
        if index >= len(arguments):
          raise ValueError("Missing builder selector")
        selected.append(arguments[index])
      elif argument.startswith("--builder="):
        selected.append(argument.split("=", 1)[1])
      index += 1
  if len(selected) > 1 or any(not name or name.startswith("-") for name in selected):
    raise ValueError("Invalid or conflicting builder selectors")
  return selected[0] if selected else environment.get("BUILDX_BUILDER") or current.get("Name", "default")
