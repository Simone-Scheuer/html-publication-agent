"""Entry point for the HTML publication agent.

Usage:
    python main.py "Create an online brochure for the City of Portland"
    python main.py "Make a publication about the history of jazz music"
    python main.py  # prompts interactively if no argument given
"""
import sys
from agent.orchestrator import run


def main() -> None:
    if len(sys.argv) > 1:
        prompt = " ".join(sys.argv[1:])
    else:
        prompt = input("Publication prompt: ").strip()
        if not prompt:
            print("No prompt provided. Exiting.")
            sys.exit(1)

    print(f"\nGenerating publication for: {prompt!r}")
    print("(This may take 30–60 seconds while the agent researches and designs...)\n")

    output_path = run(prompt)

    print(f"\nDone! Publication written to:\n  {output_path}")
    print(f"\nOpen in browser:\n  open \"{output_path}\"")


if __name__ == "__main__":
    main()
