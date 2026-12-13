import ast
import os

def parse_python_file(file_path):
    with open(file_path, "r") as f:
        code = f.read()
    tree = ast.parse(code)
    return tree

def extract_function_names(tree):
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            names.append(node.name)
    return names

if __name__ == "__main__":
    file_path = "data/sample.py"  # Replace with actual file path
    tree = parse_python_file(file_path)
    functions = extract_function_names(tree)
    print("Functions found:", functions)
