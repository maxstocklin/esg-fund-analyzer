# Batch Evaluate

Evaluates multiple questions from a YAML file by calling `evaluate_question.py` for each one. Questions with sub-questions are automatically concatenated.

## Setup

```bash
pip install -r requirements.txt
```

Create a `.env` file with your OpenRouter API key:
```
OPENROUTER_API_KEY=your_key_here
```

## Usage

```bash
python3 batch_evaluate.py <questions.yml> -r <reference.md> -p <prompt.txt>
```

### Options
- `-r, --reference`: Path to reference markdown document (required)
- `-p, --prompt`: Path to prompt template file (default: `prompt_template.txt`)
- `-d, --output-dir`: Output directory for results (default: `output`)
- `-m, --model`: OpenRouter model (default: `openai/gpt-5.2`)
- `-k, --api-key`: API key (or use `OPENROUTER_API_KEY` env var)

### Example
```bash
python3 batch_evaluate.py questions_cleaned.yml -r amas.md -p enrich_prompt_v1.txt
```

Results are saved to `output/question_*.txt`
