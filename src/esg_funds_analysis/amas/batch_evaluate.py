#!/usr/bin/env python3
"""
Batch script to evaluate multiple questions from a YAML file.
Questions can have sub-questions that will be concatenated.
Outputs are saved to separate files in the output folder.
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path
import yaml


def load_questions(filepath: str) -> list[str]:
    """Load questions from YAML file and concatenate sub-questions."""
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            data = yaml.safe_load(f)
        
        questions = []
        for item in data.get('questions', []):
            main_question = item.get('question', '').strip()
            
            # Check if there are sub-questions
            if 'sub' in item and isinstance(item['sub'], list):
                # Concatenate main question with all sub-questions
                sub_questions = [sq.strip() for sq in item['sub'] if sq.strip()]
                full_question = main_question + " " + " ".join(sub_questions)
                questions.append(full_question)
            else:
                questions.append(main_question)
        
        return questions
    except FileNotFoundError:
        print(f"Error: Questions file not found at {filepath}")
        sys.exit(1)
    except yaml.YAMLError as e:
        print(f"Error parsing YAML file: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"Error reading questions file: {e}")
        sys.exit(1)


def evaluate_question(
    question: str,
    line_number: int,
    reference: str,
    prompt: str,
    output_dir: Path,
    model: str
) -> bool:
    """Call evaluate_question.py for a single question."""
    output_file = output_dir / f"question_{line_number}.txt"
    
    cmd = [
        sys.executable,
        "evaluate_question.py",
        question,
        "--reference", reference,
        "--prompt", prompt,
        "--output", str(output_file),
        "--model", model
    ]
    
    try:
        print(f"\n{'='*80}")
        print(f"Processing question {line_number}: {question[:60]}...")
        print(f"{'='*80}")
        
        result = subprocess.run(
            cmd,
            check=True,
            capture_output=False,
            text=True
        )
        
        print(f"✓ Question {line_number} completed successfully")
        return True
        
    except subprocess.CalledProcessError as e:
        print(f"✗ Error processing question {line_number}: {e}")
        return False
    except Exception as e:
        print(f"✗ Unexpected error for question {line_number}: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(
        description="Batch evaluate multiple questions from a YAML file"
    )
    parser.add_argument(
        "questions_file",
        type=str,
        help="Path to YAML file containing questions"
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
        "--output-dir",
        "-d",
        type=str,
        default="output",
        help="Output directory for results (default: output)"
    )
    parser.add_argument(
        "--model",
        "-m",
        type=str,
        default="gpt-5.2-chat",
        help="OpenRouter model to use (default: gpt-4.1)"
    )
    
    args = parser.parse_args()
    
    # Create output directory
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"Output directory: {output_dir.absolute()}")
    
    # Load questions
    print(f"Loading questions from: {args.questions_file}")
    questions = load_questions(args.questions_file)
    print(f"Found {len(questions)} questions to process")
    
    # Process each question
    successful = 0
    failed = 0
    
    for i, question in enumerate(questions, start=1):
        if evaluate_question(
            question,
            i,
            args.reference,
            args.prompt,
            output_dir,
            args.model
        ):
            successful += 1
        else:
            failed += 1
    
    # Summary
    print(f"\n{'='*80}")
    print("BATCH EVALUATION SUMMARY")
    print(f"{'='*80}")
    print(f"Total questions: {len(questions)}")
    print(f"Successful: {successful}")
    print(f"Failed: {failed}")
    print(f"Output directory: {output_dir.absolute()}")
    print(f"{'='*80}")
    
    if failed > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
