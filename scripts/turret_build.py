"""Publish a self-contained turret from its source image and authored layer recipe."""
import hashlib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from PIL import Image

from turret_workflow import load_package, load_recipe


def build_package(source, recipe, destination):
    source, recipe, destination = (Path(item).resolve() for item in (source, recipe, destination))
    if destination.exists():
        raise FileExistsError(f"El destino ya existe: {destination}")
    art = load_recipe(recipe)
    with Image.open(source) as opened:
        if opened.format not in ("JPEG", "PNG") or getattr(opened, "n_frames", 1) != 1:
            raise ValueError("El original debe ser un JPG o un PNG estático")
        extension = ".jpg" if opened.format == "JPEG" else ".png"
        opened.verify()

    reference = "referencia/original" + extension
    if reference.casefold() in {name.casefold() for name in art.images}:
        raise ValueError(f"Ruta de capa reservada para el original: {reference}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".turret-", dir=destination.parent) as staging:
        package = Path(staging) / "paquete"
        (package / "referencia").mkdir(parents=True)
        files=set(art.images)
        if "articulation_recipe" in art.spec:
            from turret_articulation_build import authored_inputs
            files.update(authored_inputs(recipe.parent,art.spec))
        for name in sorted(files):
            target = package / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(recipe.parent / name, target)
        shutil.copyfile(source, package / reference)
        with (package / reference).open("rb") as saved:
            digest = hashlib.file_digest(saved, "sha256").hexdigest()
        if "source" in art.spec and art.spec["source"]["sha256"].lower() != digest:
            raise ValueError("El original suministrado difiere del que identifica la receta")
        spec = dict(art.spec, source={"file": reference, "sha256": digest})
        (package / "torreta.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n",
                                             encoding="utf-8")
        load_package(package)
        package.rename(destination)
    return destination
