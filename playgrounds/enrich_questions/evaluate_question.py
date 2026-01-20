#!/usr/bin/env python3
"""
Script to evaluate a question against a reference document using an LLM via Azure OpenAI.
"""
import argparse
import asyncio
import os
import sys
from pathlib import Path
import subprocess

from azure.identity.aio import (
    AzureDeveloperCliCredential,
    get_bearer_token_provider,
)
from openai import AsyncAzureOpenAI


def load_reference_document(filepath: str) -> str:
    """Load the reference markdown document from file."""
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            return f.read()
    except FileNotFoundError:
        print(f"Error: Reference document not found at {filepath}")
        sys.exit(1)
    except Exception as e:
        print(f"Error reading reference document: {e}")
        sys.exit(1)


def load_prompt_template(filepath: str) -> str:
    """Load the prompt template from file."""
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            return f.read()
    except FileNotFoundError:
        print(f"Error: Prompt template not found at {filepath}")
        sys.exit(1)
    except Exception as e:
        print(f"Error reading prompt template: {e}")
        sys.exit(1)


def build_prompt(question: str, reference_doc: str, template: str) -> str:
    """Build the prompt combining question and reference document using template."""
    return template.format(question=question, reference_doc=reference_doc)

def load_azd_env():
    """Charge les variables d'environnement depuis azd."""
    PROJECT_ROOT = Path.cwd().parent.parent

    try:
        result = subprocess.run(
            ["azd", "env", "get-values"],
            capture_output=True,
            text=True,
            check=True,
            cwd=str(PROJECT_ROOT)
        )
        for line in result.stdout.splitlines():
            if "=" in line and not line.startswith("#"):
                key, value = line.split("=", 1)
                # Retirer les guillemets si présents
                value = value.strip('"').strip("'")
                os.environ[key] = value
    except Exception as e:
        print(f"Erreur lors du chargement des variables azd: {e}")

async def call_azure_openai(prompt: str, model: str = "gpt-4") -> str:
    """Call Azure OpenAI API to evaluate the prompt using DefaultAzureCredential."""

    try:
        azure_credential = AzureDeveloperCliCredential()

        # Configuration depuis les variables d'environnement
        azure_openai_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
        if not azure_openai_endpoint:
            raise ValueError("AZURE_OPENAI_ENDPOINT n'est pas défini")
        
        token_provider = get_bearer_token_provider(
            azure_credential, "https://cognitiveservices.azure.com/.default"
        )
        
        # Initialiser le client Azure OpenAI
        client = AsyncAzureOpenAI(
            api_version="2024-02-01",
            azure_endpoint=azure_openai_endpoint,
            azure_ad_token_provider=token_provider,
        )
        
        response = await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "user", "content": prompt}
            ]
        )
        await client.close()
        await azure_credential.close()
        return response.choices[0].message.content
    except Exception as e:
        print(f"Error calling Azure OpenAI API: {e}")
        sys.exit(1)


def save_result(content: str, output_path: str) -> None:
    """Save the result to a file."""
    try:
        output_file = Path(output_path)
        output_file.parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write(content)
        print(f"Result saved to: {output_path}")
    except Exception as e:
        print(f"Error saving result: {e}")
        sys.exit(1)


async def main():
    parser = argparse.ArgumentParser(
        description="Evaluate a question against a reference document using OpenRouter LLM"
    )
    parser.add_argument(
        "question",
        type=str,
        help="The question to evaluate"
    )
    parser.add_argument(
        "--reference",
        "-r",
        type=str,
        required=True,
        help="Path to the reference markdown document"
    )
    parser.add_argument(
        "--prompt",
        "-p",
        type=str,
        default="prompt_template.txt",
        help="Path to the prompt template file (default: prompt_template.txt)"
    )
    parser.add_argument(
        "--output",
        "-o",
        type=str,
        default="result.md",
        help="Output file path (default: result.md)"
    )
    parser.add_argument(
        "--model",
        "-m",
        type=str,
        default="gpt-4",
        help="Azure OpenAI model deployment name (default: gpt-4)"
    )
    
    args = parser.parse_args()
        
    print(f"Loading prompt template: {args.prompt}")
    prompt_template = load_prompt_template(args.prompt)
    
    print(f"Loading reference document: {args.reference}")
    reference_doc = load_reference_document(args.reference)
    
    print("Building prompt...")
    prompt = build_prompt(args.question, reference_doc, prompt_template)
    
    print(f"Calling Azure OpenAI with model: {args.model}")
    load_azd_env()
    result = await call_azure_openai(prompt, args.model)
    
    print("Saving result...")
    save_result(result, args.output)
    
    print("\nEvaluation complete!")


if __name__ == "__main__":
    asyncio.run(main())
