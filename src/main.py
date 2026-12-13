from src.ingestion.ingest_github import get_pr_diff, parse_diff
from src.parsing.parse_code import parse_python_file, extract_function_names
from src.rag.setup_rag import build_rag_index

def main():
    repo_url = "owner/repo"
    pr_number = 123
    diff = get_pr_diff(repo_url, pr_number)
    files = parse_diff(diff)

    # Parse code from changed files
    code_snippets = []
    for file in files:
        if file.endswith(".py"):
            tree = parse_python_file(file)
            functions = extract_function_names(tree)
            code_snippets.extend([f"Function {func} defined" for func in functions])

    # Build RAG index
    rag_index = build_rag_index(code_snippets)
    print("RAG index ready for analysis!")

if __name__ == "__main__":
    main()
