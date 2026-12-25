"""Resolve a model key from config/models.yaml through the machine registry. Usage: python models.py <key> [field]"""
import os, sys
import yaml

def registry():
    root = os.environ.get("MODEL_STORE") or os.path.expanduser(r"~\work\models")
    reg = yaml.safe_load(open(os.path.join(root, "registry.yaml"), encoding="utf-8"))
    return os.environ.get("MODEL_STORE") or reg.get("root", root), reg["models"]

def resolve(key, field="path"):
    root, models = registry()
    return os.path.join(root, models[key][field])

if __name__ == "__main__":
    print(resolve(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "path"))
