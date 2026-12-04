# 01 - Fine-tuning a small scoring model: research notes

Research date: 2026-12-04. Read-only research; nothing was installed, downloaded or changed.
Every version-specific claim is followed by the primary source it was read from on that date.
Items marked **ESTIMATE** are reasoned numbers, not measurements. Items marked **UNVERIFIED** could not be confirmed from a primary source (collected again at the end).

Target machine: Windows 11, RTX 5060 Laptop GPU (8 GB VRAM, driver 621.24), 16 GB RAM, i7-14700HX, Python 3.12.10 native; WSL2 Ubuntu capped at 8 GB RAM.

Version snapshot used throughout:

| Package | Latest version | Source |
|---|---|---|
| torch | 2.15.0 (released 2026-10-28), requires Python >=3.11 | https://pypi.org/project/torch/ |
| transformers | 5.26.0 (released 04 Dec), requires Python >=3.11 | https://pypi.org/pypi/transformers/json , https://github.com/huggingface/transformers/releases |
| trl | 1.19.0 (released 25 Nov), requires Python >=3.11, torch>=2.6.0, transformers>=4.56.2, accelerate>=1.12.0, datasets>=4.7.0 | https://pypi.org/pypi/trl/json , https://github.com/huggingface/trl/releases |
| peft | 0.22.0 (uploaded 2026-11-19), requires Python >=3.11 | https://pypi.org/pypi/peft/json |
| bitsandbytes | 0.50.2 (released 2026-08-27), requires Python >=3.10 | https://pypi.org/project/bitsandbytes/#files |
| unsloth | 2026.12.3, requires Python >=3.9,<3.15, pins `torch<2.15.0,>=2.4.0` | https://pypi.org/pypi/unsloth/json |
| llama.cpp | release v1.1.1 and build tag b12991 (both 04 Dec) | https://github.com/ggml-org/llama.cpp/releases |
| ollama (Docker) | 0.40.21 (= `latest`, 2026-12-04) | https://hub.docker.com/v2/repositories/ollama/ollama/tags/ |

---

## 1. PyTorch for RTX 50-series (Blackwell, sm_120) on Windows + Python 3.12

- Current stable PyTorch is **2.15.0**, released 2026-10-28. (https://pypi.org/project/torch/ , https://github.com/pytorch/pytorch/releases)
- The pytorch.org install selector (Stable 2.15.0, Windows, Pip, Python) gives, for CUDA 13.2:

  ```
  pip3 install torch torchvision --index-url https://download.pytorch.org/whl/cu132
  ```

  and for CUDA 13.4: `pip3 install torch torchvision --index-url https://download.pytorch.org/whl/cu134`. The selector only offers "CUDA 13.2" and "CUDA 13.4" plus CPU. (selector data file: https://docs.pytorch.org/assets/quick-start-module.js , page: https://pytorch.org/get-started/locally/)
- CUDA 13.2 is the **stable** build and CUDA 13.4 the **experimental** build for 2.15; supported Python is >=3.11 up to 3.15. (https://github.com/pytorch/pytorch/blob/main/RELEASE.md)
- "The 2.15 wheels are `cu132` and `cu134`; `cu126` and `cu130` are no longer built." (https://github.com/pytorch/pytorch/releases/tag/v2.15.0)
- The wheel `torch-2.15.0+cu132-cp312-cp312-win_amd64.whl` exists on the cu132 index (so Python 3.12 on Windows is covered); `torch-2.15.0+cu134-cp312-cp312-win_amd64.whl` exists too. (https://download.pytorch.org/whl/cu132/torch/ , https://download.pytorch.org/whl/cu134/torch/)
- Requirement: "CUDA 13 wheels need NVIDIA driver 580 or newer and a GPU of Turing (`sm_75`) or newer". The machine's driver 621.24 satisfies this. (https://github.com/pytorch/pytorch/releases/tag/v2.15.0)
- Blackwell support was introduced in PyTorch 2.7.0 with the CUDA 12.8 builds ("NVIDIA Blackwell Architecture Support", "Help support Blackwell: Fix backward launch bounds again for sm100, sm120"). (https://github.com/pytorch/pytorch/releases/tag/v2.7.0) The 2.15.0 notes also reference sm120 kernels and "consumer Blackwell GPUs". (https://github.com/pytorch/pytorch/releases/tag/v2.15.0)
- **UNVERIFIED**: no primary page states verbatim that the cu132 Windows wheel's compiled arch list contains `sm_120`. Check after install with `python -c "import torch; print(torch.__version__, torch.cuda.get_arch_list())"`.
- The CUDA runtime is bundled in the wheel; no separate CUDA Toolkit install is needed for PyTorch itself (general PyTorch wheel behaviour; **UNVERIFIED** against a 2.15-specific statement).
- If Unsloth is used instead, torch must be 2.14.x because of its `torch<2.15.0` pin; `torch-2.14.1+cu132-cp312-cp312-win_amd64.whl` exists. (https://pypi.org/pypi/unsloth/json , https://download.pytorch.org/whl/cu132/torch/)
- `torchvision` in the official command is not needed for a text-only fine-tune; `pip3 install torch --index-url https://download.pytorch.org/whl/cu132` is the minimal form of the same command (same index, verified above).

## 2. Windows practicality

### bitsandbytes on native Windows
- Yes. bitsandbytes 0.50.2 ships `bitsandbytes-0.50.2-py3-none-win_amd64.whl` on PyPI. (https://pypi.org/project/bitsandbytes/#files)
- The official install guide lists Windows x86-64 CUDA builds for CUDA Toolkit 12.8 and 13.0-13.5 with targets including **sm100, sm120**, i.e. Blackwell is covered; install is plain `pip install bitsandbytes`. Minimums: Python >=3.10, PyTorch >=2.6. NF4/FP4 quantisation needs compute capability 6.0+. (https://huggingface.co/docs/bitsandbytes/main/en/installation)

### Unsloth on Windows
- Unsloth documents Windows support through several routes: a desktop/Studio installer, a native Conda route ("install a CUDA-enabled PyTorch, then `pip install unsloth`"), Docker (`unsloth/unsloth`, "Docker might be the easiest way for Windows users"), and WSL (Ubuntu 24.04). (https://unsloth.ai/docs/get-started/install/windows-installation.md)
- Its README uses `uv pip install unsloth --torch-backend=auto` and notes "Install torchao first on Windows". (https://github.com/unslothai/unsloth)
- Unsloth's Blackwell / RTX 50 guide covers pip/uv, Docker, conda and WSL only; it does not mention native Windows, and includes WSL notes such as raising the WSL memory limit to 16 GB for xformers builds. (https://unsloth.ai/docs/blog/fine-tuning-llms-with-blackwell-rtx-50-series-and-unsloth.md)
- Requirements page: training needs Python 3.11-3.13; "CUDA toolkit (12.4+ recommended, 12.8+ for blackwell)"; VRAM for 3B models: QLoRA (4-bit) 3.5 GB, LoRA (16-bit) 8 GB. (https://unsloth.ai/docs/get-started/fine-tuning-for-beginners/unsloth-requirements.md)
- Extra Windows-only dependencies in the package metadata: `triton-windows`, `xformers`, and the `torch<2.15.0` pin. (https://pypi.org/pypi/unsloth/json)

### Is quantised loading needed on 8 GB?
Weights in bf16 = parameter count x 2 bytes (arithmetic on the safetensors counts in section 3):

| Model | Params (safetensors) | bf16 weights | Fits 8 GB for LoRA without 4-bit? |
|---|---|---|---|
| Qwen2.5-1.5B-Instruct | 1.54B | ~3.1 GB | Yes |
| Qwen3-1.7B | 2.03B | ~4.1 GB | Yes (smaller batch) |
| Qwen3.5-2B | 2.27B | ~4.5 GB | Yes (batch 1-2) |
| Llama-3.2-3B / SmolLM3-3B | 3.21B / 3.08B | ~6.4 / 6.2 GB | No - use QLoRA 4-bit (Unsloth lists 8 GB minimum for 16-bit LoRA on 3B) |

So for the 1.5B-2B class, **4-bit loading is not needed**; plain bf16 LoRA is simpler and avoids the re-load step before merging. For 3B, use bitsandbytes NF4 (works on native Windows, see above).

### Simplest reliable path on this machine
**(a) Plain transformers + peft + trl on native Windows, bf16 LoRA.** Reasons:
- All required wheels exist for Windows / Python 3.12 / Blackwell (torch cu132, bitsandbytes if ever needed) - sources above.
- TRL's `SFTTrainer` takes a `messages` dataset directly and applies the chat template itself (section 4), so Unsloth adds no required functionality at this dataset size.
- (b) Unsloth works but adds a torch pin (2.14.x), `triton-windows`/`xformers`, and its Blackwell guide does not cover native Windows.
- (c) WSL2 is capped at 8 GB RAM on this machine; workable for a 1.5B model but leaves little headroom for merge/convert steps, and Unsloth's own guide suggests 16 GB for WSL builds. Keep WSL2 as the fallback, Kaggle after that.

Windows caveats to expect:
- Hugging Face cache uses symlinks; on Windows without Developer Mode it falls back to a degraded (copying) cache and prints a warning, which can be silenced with `HF_HUB_DISABLE_SYMLINKS_WARNING`. (https://huggingface.co/docs/huggingface_hub/main/en/guides/manage-cache.md)
- `SFTConfig` defaults `dataloader_num_workers=0` and `dataset_num_proc=None`, which avoids Windows multiprocessing issues; leave them. (https://huggingface.co/docs/trl/main/en/sft_trainer.md)
- **UNVERIFIED**: the NVIDIA Windows driver "CUDA - Sysmem Fallback Policy" can silently spill VRAM into shared system RAM (training becomes very slow instead of raising OOM). The NVIDIA support article could not be fetched (HTTP 403). Watch dedicated-vs-shared GPU memory in Task Manager during the first run.

## 3. Base model choice (1B-3B, strict JSON output)

Parameter counts, licence and gated flag are from each repo's Hub API record (`https://huggingface.co/api/models/<repo>`); other facts from the model card. GGUF sizes are from the repo file listings (`.../tree/main`).

| Model | Params | Licence | Gated | Context | Chat-template / mode quirks | GGUF builds |
|---|---|---|---|---|---|---|
| **Qwen/Qwen2.5-1.5B-Instruct** (2024-09) | 1.54B (1,543,714,304) | Apache-2.0 | No | 32,768 in, 8,192 generation | ChatML. No thinking mode. If no system message is given the template injects "You are Qwen, created by Alibaba Cloud. You are a helpful assistant."; eos `<\|im_end\|>`, pad `<\|endoftext\|>`. Card claims improvements in "generating structured outputs especially JSON". Text-only causal LM. | Official `Qwen/Qwen2.5-1.5B-Instruct-GGUF` (q2_k ... q8_0, fp16); q4_k_m = 1.12 GB |
| Qwen/Qwen3-1.7B (2025-04) | Card: 1.7B (1.4B non-embedding); safetensors 2.03B | Apache-2.0 | No | 32,768 | **Thinking ON by default**; hard switch `enable_thinking=False` in `apply_chat_template`; `/think` `/no_think` soft switches; card says do not use greedy decoding in thinking mode; non-thinking sampling T=0.7, top_p=0.8, top_k=20. Text-only. | Official `Qwen/Qwen3-1.7B-GGUF` has only Q8_0 (1.83 GB); `unsloth/Qwen3-1.7B-GGUF` Q4_K_M = 1.11 GB |
| Qwen/Qwen3.5-2B (2026-02-28) | 2.27B (card: 2B) | Apache-2.0 | No | 262,144 | Multimodal (`image-text-to-text`, vision encoder); hybrid layers (Gated DeltaNet + gated attention). "operates in non-thinking mode by default"; `/think` soft switch not supported; card warns the 2B "is more prone to entering thinking loops"; recommended non-thinking text sampling T=1.0, top_p=1.0, top_k=20, presence_penalty=2.0; "The latest `transformers` is required". | No official/ggml-org GGUF found in Hub search; `unsloth/Qwen3.5-2B-GGUF` Q4_K_M = 1.28 GB (+ optional mmproj 0.67 GB), also bartowski, lmstudio-community |
| meta-llama/Llama-3.2-1B-Instruct (2024-09) | 1.24B | Llama 3.2 Community License | **Yes** (manual; must share contact info with Meta) | 128k | Llama-3 header template, no thinking. Licence requires shipping the agreement, "Built with Llama", and derived model names beginning with "Llama". Knowledge cutoff Dec 2023. | Community: `bartowski/Llama-3.2-1B-Instruct-GGUF` Q4_K_M = 0.81 GB |
| meta-llama/Llama-3.2-3B-Instruct (2024-09) | 3.21B | same | **Yes** | 128k | same | `bartowski/Llama-3.2-3B-Instruct-GGUF` Q4_K_M = 2.02 GB |
| google/gemma-3-1b-it (2025-03) | 1.00B (999,885,952) | Gemma terms (`gemma`) | **Yes** (accept Google licence; processed immediately) | 32K input, 8,192 output | Gemma `<start_of_turn>` template; TRL notes the Gemma 3 template supports system messages. | `ggml-org/gemma-3-1b-it-GGUF` Q4_K_M = 0.81 GB; `ggml-org/gemma-3-1b-it-qat-GGUF` |
| google/gemma-4-E2B-it (2026-03-02) | 2.3B effective, 5.1B with embeddings (safetensors 5,123,178,051) | Apache-2.0 | No | 128K | Multimodal (text, image, audio). Native `system` role. Thinking is enabled by a `<\|think\|>` token at the start of the system prompt / `enable_thinking=True`, off otherwise. Sampling T=1.0, top_p=0.95, top_k=64. Loaded with `AutoModelForMultimodalLM`. | Official `google/gemma-4-E2B-it-qat-q4_0-gguf`: 3.35 GB + mmproj 0.99 GB |
| HuggingFaceTB/SmolLM2-1.7B-Instruct (2024-10) | 1.71B | Apache-2.0 | No | Not stated on the card (**UNVERIFIED**; a separate `-16k` variant repo exists) | ChatML-style, no thinking; "primarily understand and generate content in English". | Official `HuggingFaceTB/SmolLM2-1.7B-Instruct-GGUF` q4_k_m = 1.06 GB |
| HuggingFaceTB/SmolLM3-3B (2025-07) | 3.08B | Apache-2.0 | No | Trained on 64k, up to 128k with YaRN | **Extended thinking ON by default**; turn off with `/no_think` in the system prompt or `enable_thinking=False` (system-prompt flag overrides the kwarg). Template already contains generation markers (TRL cites it as the example). | `ggml-org/SmolLM3-3B-GGUF` Q4_K_M = 1.92 GB |
| LiquidAI/LFM3-1.7B (2026-10-23) | 1.73B | "LFM Open License v1.0" (custom, tagged `other`) | No | 256K | Hybrid conv + attention. ChatML-like with `<\|startoftext\|>`. "Reasoning is enabled by default"; `enable_thinking=False` "can be inconsistent". Quick-start uses `trust_remote_code=True`. Benchmarks used "a llama.cpp build with LFM3 support". Not in TRL's bundled training-template list (only LFM2 / LFM2.5 are). | Official `LiquidAI/LFM3-1.7B-GGUF` Q4_K_M = 1.10 GB |

Sources:
- Qwen2.5-1.5B: https://huggingface.co/api/models/Qwen/Qwen2.5-1.5B-Instruct , https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct , https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct/raw/main/tokenizer_config.json , https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF
- Qwen3-1.7B: https://huggingface.co/api/models/Qwen/Qwen3-1.7B , https://huggingface.co/Qwen/Qwen3-1.7B , https://huggingface.co/Qwen/Qwen3-1.7B-GGUF , https://huggingface.co/unsloth/Qwen3-1.7B-GGUF
- Qwen3.5-2B: https://huggingface.co/api/models/Qwen/Qwen3.5-2B , https://huggingface.co/Qwen/Qwen3.5-2B , https://huggingface.co/unsloth/Qwen3.5-2B-GGUF , search https://huggingface.co/api/models?search=Qwen3.5-2B-GGUF
- Llama 3.2: https://huggingface.co/api/models/meta-llama/Llama-3.2-1B-Instruct , https://huggingface.co/meta-llama/Llama-3.2-3B-Instruct , https://huggingface.co/bartowski/Llama-3.2-3B-Instruct-GGUF , https://huggingface.co/bartowski/Llama-3.2-1B-Instruct-GGUF
- Gemma 3 1B: https://huggingface.co/api/models/google/gemma-3-1b-it , https://huggingface.co/google/gemma-3-1b-it , https://huggingface.co/ggml-org/gemma-3-1b-it-GGUF
- Gemma 4 E2B: https://huggingface.co/api/models/google/gemma-4-E2B-it , https://huggingface.co/google/gemma-4-E2B-it , https://huggingface.co/google/gemma-4-E2B-it-qat-q4_0-gguf
- SmolLM2 / SmolLM3: https://huggingface.co/api/models/HuggingFaceTB/SmolLM2-1.7B-Instruct , https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct , https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct-GGUF , https://huggingface.co/api/models/HuggingFaceTB/SmolLM3-3B , https://huggingface.co/HuggingFaceTB/SmolLM3-3B , https://huggingface.co/ggml-org/SmolLM3-3B-GGUF
- LFM3: https://huggingface.co/api/models/LiquidAI/LFM3-1.7B , https://huggingface.co/LiquidAI/LFM3-1.7B , https://huggingface.co/LiquidAI/LFM3-1.7B-GGUF
- TRL bundled training templates (which families get `assistant_only_loss` patched automatically, incl. Qwen2.5, Qwen3, Qwen3.5 think/nothink, Llama 3.x, Gemma3/4, SmolLM2, LFM2/2.5): https://huggingface.co/docs/trl/main/en/chat_templates.md

Other 2026 small models seen in the Hub listings but not evaluated in depth: Qwen3.5-0.8B and Qwen3.5-4B (2026-02), Gemma 4 E4B (2026-03), openbmb MiniCPM5-2B (2026-09), NVIDIA Nemotron 3.5 Bolt E4B (2026-10). No SmolLM4 and no small Llama 4 exist in the HuggingFaceTB / meta-llama listings. (https://huggingface.co/api/models?author=Qwen&sort=createdAt&direction=-1 , https://huggingface.co/api/models?author=google&search=gemma&sort=createdAt&direction=-1 , https://huggingface.co/api/models?author=HuggingFaceTB&sort=createdAt&direction=-1 , https://huggingface.co/api/models?author=meta-llama&sort=createdAt&direction=-1)

No primary benchmark compares these models on rubric-scoring JSON tasks; relative quality for this task is **UNVERIFIED** and should be measured on a held-out split.

### Pick
- **Recommended: Qwen/Qwen2.5-1.5B-Instruct.** Apache-2.0 and ungated (no licence click-through, redistribution of merged weights is simple); plain text-only causal LM (no vision tower, no hybrid layers); **no thinking mode to disable** in training or serving; 3.1 GB in bf16 so no 4-bit loading on 8 GB; TRL ships a patched Qwen2.5 training template for assistant-only loss; official GGUF repo exists for a pre-fine-tune baseline; Q4_K_M is 1.12 GB, which fits a GitHub release asset and a small pod.
- **Runner-up: Qwen/Qwen3-1.7B.** Same licence, same toolchain and same LoRA recipe (drop-in swap of the model id), one generation newer. Cost: thinking is on by default, so `enable_thinking=False` must be applied consistently in training data rendering and at serving time (`--reasoning off` / `chat_template_kwargs`, section 6); ~4.1 GB in bf16.
- If quality is still short: Qwen3.5-2B (newest, non-thinking by default, but multimodal + hybrid architecture means more toolchain risk and an unusual recommended `presence_penalty=2.0`), or a 3B model (SmolLM3-3B Apache-2.0, or Llama-3.2-3B which is gated with naming/attribution obligations) trained with QLoRA.

## 4. Training recipe (TRL SFTTrainer + LoRA)

### Current API (TRL 1.19.0)
- Signature: `SFTTrainer(model, args=SFTConfig, data_collator, train_dataset, eval_dataset, processing_class, ..., quantization_config, peft_config, formatting_func)`. `model` may be a Hub id string, a loaded model, or a `PeftModel`. (https://huggingface.co/docs/trl/main/en/sft_trainer.md)
- A dataset with a `messages` column (list of `{"role","content"}`) is the "conversational language modeling" format; "When provided with a conversational dataset, the trainer will automatically apply the chat template to the dataset." No `formatting_func` is needed. (same page)
- Argument names in the current signature (older tutorials differ - none of `tokenizer=`, `max_seq_length=`, `evaluation_strategy=` appear any more):
  - `processing_class` (the tokenizer/processor), `max_length` (default **1024**), `eval_strategy`, `dataset_kwargs` (only `skip_prepare_dataset` supported), `chat_template_path`, `eos_token`, `packing`, `padding_free`, `assistant_only_loss`, `completion_only_loss`. `pad_token` in `SFTConfig` is deprecated (removal in v2.0.0). (same page)
  - `quantization_config` (a `BitsAndBytesConfig`) is now a direct `SFTTrainer` argument; "Combine with `peft_config` for QLoRA training." (same page, and https://huggingface.co/docs/trl/main/en/peft_integration.md)
  - Model kwargs go in `SFTConfig(model_init_kwargs={...})` and the key is `dtype` (not `torch_dtype`), e.g. `model_init_kwargs={"dtype": torch.bfloat16}`. (same page)
- **Trap 1:** when `model` is a string, "If `dtype` is not specified in `args.model_init_kwargs`, it defaults to `float32`". For a 1.54B model that is ~6.2 GB of weights - set bf16 explicitly. (same page)
- **Trap 2:** `max_length` defaults to 1024 and `truncation_mode` only supports `"keep_start"`, so an over-long example loses its end - which is the assistant JSON. Measure token lengths of all examples and set `max_length` above the maximum (e.g. 2048). (same page)
- `SFTConfig` defaults that differ from `TrainingArguments`: `gradient_checkpointing=True`, `bf16=True` (if `fp16` not set), `learning_rate=2e-5`, `logging_steps=10`; `report_to` defaults to `'none'`. v1.18 added `activation_checkpointing` as the new name for gradient checkpointing (tied to transformers 5.23). (https://huggingface.co/docs/trl/main/en/sft_trainer.md , https://github.com/huggingface/trl/releases)
- `assistant_only_loss=True` computes loss on assistant tokens only; it needs `{% generation %}` markers in the chat template and "For known model families ... TRL automatically patches the template". Qwen2.5 is in the bundled list. (https://huggingface.co/docs/trl/main/en/sft_trainer.md , https://huggingface.co/docs/trl/main/en/chat_templates.md)
- v1.19.0: `SFTTrainer` adds the end-of-turn token to `generation_config.eos_token_id` when missing; minimums rose to `peft>=0.18.0`, `accelerate>=1.12.0`. transformers 5.24.0 notes say "`peft>=0.22.0` is now required". (https://github.com/huggingface/trl/releases , https://github.com/huggingface/transformers/releases)
- Install per TRL docs: `pip install trl[peft]` (plus `pip install bitsandbytes` only for QLoRA). (https://huggingface.co/docs/trl/main/en/peft_integration.md)
- transformers 5.26.0 was published on the research date; pin exact versions in a requirements file and fall back to 5.25.1 if a same-day regression shows up. (https://github.com/huggingface/transformers/releases)

### Sketch (not executed)

```python
import torch
from datasets import load_dataset
from peft import LoraConfig
from trl import SFTConfig, SFTTrainer

ds = load_dataset("json", data_files="data/train.jsonl", split="train").train_test_split(test_size=0.1, seed=42)

peft_config = LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, bias="none",
                         task_type="CAUSAL_LM", target_modules="all-linear")

args = SFTConfig(
    output_dir="out/qwen25-1.5b-scorer-lora",
    model_init_kwargs={"dtype": torch.bfloat16},   # default would be float32
    max_length=2048,                                # default 1024 truncates the JSON answer
    assistant_only_loss=True,
    learning_rate=2e-4, num_train_epochs=3,
    per_device_train_batch_size=4, gradient_accumulation_steps=4,
    lr_scheduler_type="cosine", warmup_steps=10, weight_decay=0.01,
    eval_strategy="epoch", save_strategy="epoch", logging_steps=5, seed=42,
)

trainer = SFTTrainer(model="Qwen/Qwen2.5-1.5B-Instruct", args=args,
                     train_dataset=ds["train"], eval_dataset=ds["test"], peft_config=peft_config)
trainer.train()
trainer.save_model("out/qwen25-1.5b-scorer-lora/final")   # adapter only, a few tens of MB
```

For a 3B model add `quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True)` to `SFTTrainer(...)` and drop batch size to 1-2. (https://huggingface.co/docs/trl/main/en/peft_integration.md)

### LoRA / optimiser settings for 300-600 examples

| Setting | Value | Basis |
|---|---|---|
| `target_modules` | `"all-linear"` | "LoRA performs better when applied to all weight matrices"; attention-only underperforms even at higher rank. (https://huggingface.co/docs/trl/main/en/lora_without_regret.md , https://huggingface.co/docs/peft/main/en/developer_guides/lora.md) |
| `r` / `lora_alpha` | 16 / 32 (try 32 / 32 if underfitting) | TRL: typical r 8-64, alpha "typically 2x the rank"; Unsloth: r 16 or 32, alpha = r or 2r. Rank 256 is only advised for "post-training scale" datasets, far larger than this one. (https://huggingface.co/docs/trl/main/en/peft_integration.md , https://unsloth.ai/docs/get-started/fine-tuning-llms-guide/lora-hyperparameters-guide , https://huggingface.co/docs/trl/main/en/lora_without_regret.md) |
| `lora_dropout` | 0.05 (raise to 0.1 if overfitting) | TRL "typical: 0.05-0.1"; Unsloth 0-0.1. (same pages) |
| Learning rate | 2e-4 | TRL table: SFT with LoRA `2.0e-4` (10x the full-FT rate); Unsloth "Start at 2e-4". (same pages) |
| Epochs | 3 (range 2-4, choose by eval loss) | Unsloth: 1-3, more risks overfitting; training loss below ~0.2 suggests overfitting. (Unsloth page) |
| Batch / accumulation | 4 x 4 = effective 16 (use 2 x 8 if VRAM is tight) | Effective batch < 32 recommended for LoRA; Unsloth suggests effective 16. With ~540 training rows this is ~34 optimiser steps per epoch, ~100 total. (same pages) |
| Warmup / scheduler / decay | ~10 steps (5-10%), cosine or linear, weight_decay 0.01 | Unsloth page |
| Loss masking | `assistant_only_loss=True` | Train only on the JSON reply. (TRL SFT page) |
| Eval | hold out ~10%, `eval_strategy="epoch"`, plus an offline check: JSON validity rate, score exact/within-1 agreement, evidence-id validity | Project requirement; eval mechanics from TRL SFT page |

Data-format notes: keep the assistant content as the exact compact JSON string with a fixed key order (`score`, `confidence`, `evidence_ids`, `reason`) and nothing else, and use the same system prompt text at inference as in training.

### VRAM and time on the RTX 5060 Laptop (8 GB) - ESTIMATES, not measured
- Qwen2.5-1.5B, bf16 LoRA r=16 all-linear (~18.5M trainable params by arithmetic on the layer shapes), gradient checkpointing on, `max_length` 2048: weights ~3.1 GB + adapter/optimizer ~0.2 GB + activations ~1-2.5 GB = **~4.5-6.5 GB at batch 4; ~4-5 GB at batch 2**. **ESTIMATE.**
- Wall-clock: 600 examples x 3 epochs x ~1,000 tokens = ~1.8M training tokens; expect **roughly 5-20 minutes** for the 1.5B model and **15-45 minutes** for a 3B QLoRA run. **ESTIMATE.**
- Reference point from a primary source: Unsloth lists 3.5 GB (QLoRA) and 8 GB (16-bit LoRA) as minimum VRAM for 3B models. (https://unsloth.ai/docs/get-started/fine-tuning-for-beginners/unsloth-requirements.md)

## 5. Merge, convert to GGUF, quantise (llama.cpp)

Script and tool names as they exist today at the llama.cpp repo root: `convert_hf_to_gguf.py`, `convert_lora_to_gguf.py`, `convert_hf_to_gguf_update.py`, `convert_llama_ggml_to_gguf.py`; binaries `llama-quantize`, `llama-export-lora`, `llama-server`. (https://api.github.com/repos/ggml-org/llama.cpp/contents/ , https://github.com/ggml-org/llama.cpp/blob/master/tools/quantize/README.md , https://github.com/ggml-org/llama.cpp/blob/master/tools/export-lora/README.md)

### Route A (recommended): merge in Python, then convert the merged model
1. Merge with PEFT - load the base model un-quantised, attach the adapter, merge, save:
   ```python
   base = AutoModelForCausalLM.from_pretrained("Qwen/Qwen2.5-1.5B-Instruct", dtype=torch.bfloat16)
   model = PeftModel.from_pretrained(base, "out/.../final").merge_and_unload()
   model.save_pretrained("out/merged"); tokenizer.save_pretrained("out/merged")
   ```
   (`merge_and_unload` usage: https://huggingface.co/docs/trl/main/en/peft_integration.md) If the adapter was trained with QLoRA, still merge into a freshly loaded bf16 base: merging into bitsandbytes weights dequantises, adds, and re-quantises, which accumulates rounding error. (https://huggingface.co/docs/peft/main/en/developer_guides/quantization.md)
2. Convert to GGUF:
   ```
   python convert_hf_to_gguf.py out/merged --outfile scorer-bf16.gguf --outtype bf16
   ```
   `--outtype` choices: `f32, f16, bf16, q8_0, tq1_0, tq2_0, auto` (default `auto`); positional arg is the local model directory. (https://raw.githubusercontent.com/ggml-org/llama.cpp/master/convert_hf_to_gguf.py , example form in https://github.com/ggml-org/llama.cpp/blob/master/tools/quantize/README.md)
3. Quantise:
   ```
   llama-quantize scorer-bf16.gguf scorer-Q4_K_M.gguf Q4_K_M
   ```
   (https://github.com/ggml-org/llama.cpp/blob/master/tools/quantize/README.md)

Where to get the tools without compiling: release assets include `llama-b12991-bin-win-cpu-x64.zip` (https://github.com/ggml-org/llama.cpp/releases); the Docker image `ghcr.io/ggml-org/llama.cpp:full` "includes ... the tools to convert ... and convert into 4-bit quantization" (https://github.com/ggml-org/llama.cpp/blob/master/docs/docker.md). **UNVERIFIED**: that the Windows CPU zip contains `llama-quantize.exe`, and the exact sub-commands of the `full` image for convert/quantise (the doc page only shows `--all-in-one` and `--run`). Building from source is `cmake -B build` then `cmake --build build --config Release` and needs Visual Studio 2022 C++ tools on Windows. (https://github.com/ggml-org/llama.cpp/blob/master/docs/build.md)

### Route B: keep the adapter separate
- `python convert_lora_to_gguf.py <peft_adapter_dir> --base <base_model_dir> --outtype f16` converts a PEFT adapter (reads `adapter_config.json` + `adapter_model.safetensors`) to a GGUF LoRA; only the base model's config is needed, not its weights; `--base-model-id` can fetch the config from the Hub. (https://raw.githubusercontent.com/ggml-org/llama.cpp/master/convert_lora_to_gguf.py)
- Then either merge on the GGUF side with `llama-export-lora -m base-f16.gguf --lora adapter.gguf -o merged-f16.gguf` (default output is f16) and quantise, or load at serve time with `llama-server --lora adapter.gguf`. (https://github.com/ggml-org/llama.cpp/blob/master/tools/export-lora/README.md , https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)
- Hosted alternative: the Hugging Face Spaces GGUF-my-repo and GGUF-my-LoRA do the same conversions for models already on the Hub. (https://github.com/ggml-org/llama.cpp/blob/master/docs/models.md)

### File size and RAM at Q4_K_M
- Q4_K_M is ~4.89 bits/weight (table for Llama-3.1-8B). (https://github.com/ggml-org/llama.cpp/blob/master/tools/quantize/README.md)
- Measured file sizes of real GGUFs: Qwen2.5-1.5B q4_k_m **1.12 GB** (q5_k_m 1.29 GB, q8_0 1.89 GB, fp16 3.56 GB); Qwen3-1.7B Q4_K_M 1.11 GB; Qwen3.5-2B Q4_K_M 1.28 GB; Llama-3.2-3B Q4_K_M **2.02 GB**; SmolLM3-3B Q4_K_M 1.92 GB. (repo listings cited in section 3)
- "Memory and disk needs are currently the same, since models are fully loaded into memory." (https://github.com/ggml-org/llama.cpp/blob/master/tools/quantize/README.md)
- Process RAM = file size + KV cache + overhead. **ESTIMATE**: 1.5B at 4,096 context ~1.3-1.8 GB (pod request 2Gi, limit 3Gi); 3B at 4,096 context ~2.6-3.3 GB (limit 4Gi).

### CPU speed - ESTIMATES (no primary benchmark found for these models on this CPU)
- 1.5B Q4_K_M: ~40-70 tokens/s generation with 8 threads on the host i7-14700HX; ~20-35 tokens/s in a pod limited to 4 CPUs. 3B Q4_K_M: roughly half of that.
- Prompt processing is typically several times faster than generation, but a 1,000-1,500 token prompt (idea + evidence) still costs seconds on 4 CPUs; a ~100-token JSON reply adds ~3-5 s. Measure with `llama-bench` and set `-t` to the pod's CPU limit. **UNVERIFIED** until measured.

## 6. Serving

### llama.cpp server image
- Registry `ghcr.io/ggml-org/llama.cpp`; flavours `:full`, `:light`, `:server` ("This image only includes the `llama-server` executable"), platforms linux/amd64, linux/arm64, linux/s390x; backend suffixes `-cuda`/`-cuda12`, `-cuda13`, `-rocm`, `-musa`, `-intel`, `-vulkan`, `-openvino`. (https://github.com/ggml-org/llama.cpp/blob/master/docs/docker.md)
- Tag convention seen on the package page: floating `server`; release-pinned `server-v1.1.1`; per-build `server-b12973`; combined forms such as `server-cuda12-v1.1.1`. Pin a release or build tag rather than `server`. (https://github.com/ggml-org/llama.cpp/pkgs/container/llama.cpp , https://github.com/ggml-org/llama.cpp/pkgs/container/llama.cpp/versions?filters%5Bversion_type%5D=tagged)
- Run example: `docker run -v /path/to/models:/models -p 8080:8080 ghcr.io/ggml-org/llama.cpp:server -m /models/model.gguf --port 8080 --host 0.0.0.0`. (https://github.com/ggml-org/llama.cpp/blob/master/docs/docker.md)
- The CPU Dockerfile's server stage: Ubuntu 26.04 base with `libgomp1`, `curl`, `ffmpeg`; `ENV LLAMA_ARG_HOST=0.0.0.0`, `LLAMA_ARG_PORT=8080`; `HEALTHCHECK` = `curl -f http://localhost:8080/health`; `ENTRYPOINT /app/llama-server`; **no `USER` directive, so it runs as root unless overridden**. (https://raw.githubusercontent.com/ggml-org/llama.cpp/master/.devops/cpu.Dockerfile)
- Outside the image the binary's documented defaults are host 127.0.0.1 and "port to listen (default: 9931)"; always set host/port explicitly. (https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)

### Endpoints
- `GET /health` (alias `/v1/health`), public (no API-key check): **503** `{"error": {"code": 503, "message": "Loading model", "type": "unavailable_error"}}` while loading, **200** `{"status": "ok"}` when ready. There is **no `/ready` endpoint**; use `/health` for both Kubernetes probes (startup/readiness tolerate the 503 phase). (https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)
- `POST /v1/chat/completions` (OpenAI-compatible), `POST /completion`, `POST /v1/embeddings`, `POST /v1/responses`, `POST /v1/messages` (Anthropic-compatible), `GET /v1/models`, `GET /props`, `GET /metrics` (only with `--metrics`). Errors use the OpenAI error format. (same page)
- Useful flags / env vars: `-m` (`LLAMA_ARG_MODEL`), `-hf <user>/<model>[:quant]` (`LLAMA_ARG_HF_REPO`, quant defaults to Q4_K_M), `-mu/--model-url` (`LLAMA_ARG_MODEL_URL`), `-c/--ctx-size`, `-t/--threads`, `-np/--parallel`, `--alias`, `--api-key`, `--no-webui`, `--metrics`, `--lora`, `--chat-template-file`, `--chat-template-kwargs`, `-rea/--reasoning [on|off|auto]`, `--reasoning-budget N` (0 = end thinking immediately). (same page)

### Constraining output to a JSON schema
- On `/v1/chat/completions`, `response_format` supports plain JSON `{"type": "json_object"}` and schema-constrained JSON: `{"type": "json_object", "schema": {...}}`, `{"type": "json_schema", "schema": {...}}`, and the OpenAI wrapper `{"type": "json_schema", "json_schema": {"name": ..., "strict": ..., "schema": {...}}}`. (https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)
- On `/completion`, the fields are `json_schema` ("Set a JSON schema for grammar-based sampling") and `grammar` (raw GBNF). (same page)
- The schema is compiled to a GBNF grammar that masks invalid tokens at sampling time; "The JSON schema is only used to constrain the model output and is not injected into the prompt." (https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md)
- Limits that matter for `{score, confidence, evidence_ids, reason}`:
  - `minimum`/`maximum` are "only supported for `"type": "integer"` for now, not `number`" - so `score` 0-5 can be enforced as an integer, but **`confidence` 0-1 is not range-enforced**; validate it in the service.
  - "`additionalProperties` defaults to `false`"; "Unsupported features are skipped silently"; `pattern` must start with `^` and end with `$`. (same page)
  - A grammar cannot guarantee completion: if `max_tokens` is hit mid-object the JSON is truncated, and it cannot check that `evidence_ids` refer to ids actually present in the request. Keep the application-side validate / retry-once / hosted-fallback path.
- Thinking-capable models (Qwen3, SmolLM3, LFM3): disable reasoning with `--reasoning off` or `--reasoning-budget 0`, or per request `"chat_template_kwargs": {"enable_thinking": false}`. Not needed for Qwen2.5. (https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)

### Ollama, briefly
- Image `ollama/ollama`, port 11434, model store at `/root/.ollama`; documented run: `docker run -d -v ollama:/root/.ollama -p 11434:11434 --name ollama ollama/ollama`. (https://docs.ollama.com/docker)
- Its Dockerfile's final stage is Ubuntu 24.04, `ENTRYPOINT /bin/ollama`, `CMD serve`, `OLLAMA_HOST=0.0.0.0:11434`, **no `USER` directive (root)**, and there is no CPU-only image: the default archive bundles CPU, CUDA v12/v13, Vulkan and MLX backends. `latest` (0.40.21) is **3.47 GB** compressed for amd64. (https://raw.githubusercontent.com/ollama/ollama/main/Dockerfile , https://hub.docker.com/v2/repositories/ollama/ollama/tags/)
- Structured output: native `/api/chat` takes `format` = `"json"` or a JSON schema; the OpenAI-compatible `/v1/chat/completions` lists `response_format` and "JSON mode" as supported (the page does not say whether `json_schema` is honoured there). (https://docs.ollama.com/capabilities/structured-outputs , https://docs.ollama.com/api/openai-compatibility)
- Custom GGUF needs a Modelfile (`FROM /path/to/file.gguf`) and an `ollama create my-model` step that imports it into Ollama's store; Ollama does not quantise GGUFs on import. (https://docs.ollama.com/import)
- Operational defaults: models unload after 5 minutes (`OLLAMA_KEEP_ALIVE`), default context 4096 (`OLLAMA_CONTEXT_LENGTH`), models dir via `OLLAMA_MODELS`; the FAQ documents no health endpoint. (https://docs.ollama.com/faq)

### Which is lighter / easier as a non-root container
**llama.cpp `:server`.** It is a single binary that reads a `.gguf` straight from a mounted read-only volume (`-m /models/scorer-Q4_K_M.gguf`) or pulls one at start-up (`-hf user/repo:Q4_K_M` or `--model-url`), has a real loading-aware `/health`, a built-in Docker `HEALTHCHECK`, and per-request JSON-schema grammars. Ollama's image is 3.47 GB with GPU runtimes that a CPU-only pod never uses, needs an import step into a writable model store under `/root/.ollama`, and unloads the model after 5 idle minutes by default.

Non-root: neither image declares a non-root user. For llama.cpp set `securityContext: {runAsNonRoot: true, runAsUser: 1000, allowPrivilegeEscalation: false, readOnlyRootFilesystem: true}` with the model on a read-only volume; if using `-hf`/`--model-url`, mount a writable cache dir (the docs name `LLAMA_CACHE`). **UNVERIFIED**: this was not run; the size of the `:server` image is not shown on the GHCR page; token handling for private Hub repos is not covered in the pages read.

Suggested pod shape (design note, not from a source): the service's own small HTTP app exposes `POST /score`, `/health`, `/ready` and calls `llama-server` over localhost as a second container in the same pod; `/ready` returns 200 only when llama-server's `/health` returns 200. An in-process alternative is `llama-cpp-python` (0.3.38 on PyPI, https://pypi.org/pypi/llama-cpp-python/json) - one container, but whether prebuilt CPU wheels exist for the current release is **UNVERIFIED**.

## 7. Hosting the weights outside git

| Option | Limits | Source |
|---|---|---|
| Plain git on GitHub | Warning above 50 MiB; "GitHub blocks files larger than 100 MiB"; repos ideally < 1 GB, strongly recommended < 5 GB | https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github |
| Git LFS on GitHub | Max file size 2 GB (Free, Pro), 4 GB (Team), 5 GB (Enterprise Cloud). LFS storage/bandwidth quota not stated on that page (**UNVERIFIED**) | https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-git-large-file-storage |
| **GitHub release asset** | "Each file included in a release must be under 2 GiB."; "no limit on the total size of a release, nor bandwidth usage"; up to 1000 assets per release | https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases |
| **Hugging Face Hub model repo** | Free account: public storage "Best-effort", private storage 100 GB; no per-repo size limit; recommended file size < 200 GB, hard limit 500 GB per file; < 100k files per repo | https://huggingface.co/docs/hub/storage-limits.md |
| GHCR (model baked into an image or pushed as an OCI artifact) | 10 GB per layer; "10 minute timeout limit for uploads"; public packages free; "Container image storage and bandwidth for the Container registry is currently free"; private-package quota on GitHub Free is 500 MB storage / 1 GB transfer per month for non-container packages | https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry , https://docs.github.com/en/billing/concepts/product-billing/github-packages |
| Kubernetes `image` volume (mount an OCI image/artifact read-only as a volume) | "Stable since Kubernetes v1.36; enabled by default"; first available in v1.31; the container runtime must support it | https://kubernetes.io/docs/tasks/configure-pod-container/image-volumes/ |

How the sizes map: the 1.5B Q4_K_M GGUF (1.12 GB) and the LoRA adapter fit as GitHub release assets; a 3B Q4_K_M (2.02 GB decimal = 1.88 GiB) is just under the 2 GiB asset limit; bf16 GGUFs (3.5 GB+) do not fit a release asset unless split (`convert_hf_to_gguf.py --split-max-size`). A 1.1 GB image layer pushed to GHCR over a slow uplink can hit the 10-minute upload timeout.

Hub CLI as documented today: `hf auth login`, `hf repos create <name> --private`, `hf upload <repo_id> <local_path> [path_in_repo]`, `hf download <repo_id> <file> --local-dir <dir>`. (https://huggingface.co/docs/huggingface_hub/main/en/guides/cli.md) `llama-server -hf <user>/<repo>[:quant]` can pull a GGUF from the Hub at start-up. (https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)

Licence note when publishing merged weights: Qwen2.5 is Apache-2.0 (keep the licence/attribution); Llama 3.2 derivatives must ship the licence, show "Built with Llama" and be named "Llama..."; Gemma 3 is under Google's Gemma terms. (model cards cited in section 3)

---

## Recommendation

1. **Base model:** `Qwen/Qwen2.5-1.5B-Instruct` (Apache-2.0, ungated, text-only, no thinking mode). Runner-up `Qwen/Qwen3-1.7B` with `enable_thinking=False` everywhere.
2. **Training toolchain:** native Windows, Python 3.12, `pip3 install torch torchvision --index-url https://download.pytorch.org/whl/cu132`, then `trl[peft]` (TRL 1.19.0, PEFT 0.22.0, transformers 5.25/5.26) and `datasets`. Plain bf16 LoRA through `SFTTrainer` on the `messages` JSONL; no bitsandbytes and no Unsloth for the 1.5B model. Set `model_init_kwargs={"dtype": torch.bfloat16}`, `max_length` above the longest example, `assistant_only_loss=True`, LoRA r=16 / alpha=32 / dropout 0.05 / `all-linear`, lr 2e-4, 3 epochs, effective batch 16. Fallbacks in order: WSL2 (raise its RAM cap first), then Kaggle.
3. **Packaging:** merge with `merge_and_unload()` into a bf16 base, `convert_hf_to_gguf.py --outtype bf16`, `llama-quantize ... Q4_K_M` (expect ~1.1 GB).
4. **Serving:** `ghcr.io/ggml-org/llama.cpp:server-v1.1.1` (pinned), CPU-only, model mounted read-only or pulled with `-hf`; `response_format` JSON schema on `/v1/chat/completions`; readiness from `GET /health`; run as non-root via `securityContext`. A thin wrapper provides `/score`, `/health`, `/ready` and keeps validate / retry-once / hosted fallback.
5. **Weights hosting:** Hugging Face Hub model repo (adapter + GGUF) as the primary source, GitHub release asset as a mirror; nothing above 100 MiB in git.

Main risks: (a) scoring quality of a 1.5B model on rubric judgement is unmeasured - build the held-out evaluation first and be ready to move to the runner-up or a 3B QLoRA; (b) grammar guarantees syntax only - number ranges for `confidence`, evidence-id validity and truncation still need application checks; (c) CPU latency inside a CPU-limited pod for long evidence prompts; (d) fast-moving stack - transformers 5.26.0 and llama.cpp builds were released on the research date, so pin versions; (e) the sm_120 arch list of the cu132 Windows wheel and all VRAM/time/tokens-per-second figures are unconfirmed until first run.

## UNVERIFIED items

1. That the `torch 2.15.0+cu132` Windows wheel's compiled arch list includes `sm_120` (implied by release notes since 2.7.0; check `torch.cuda.get_arch_list()`).
2. That PyTorch CUDA wheels need no separate CUDA Toolkit install (general behaviour, no 2.15-specific statement read).
3. NVIDIA "CUDA - Sysmem Fallback Policy" behaviour on Windows (support article returned HTTP 403).
4. All VRAM, wall-clock, process-RAM and CPU tokens/second figures (marked ESTIMATE); no primary benchmark exists for these models on this hardware.
5. Relative task quality of the candidate models for rubric scoring with JSON output (no primary benchmark).
6. SmolLM2-1.7B-Instruct context length (not stated on its card).
7. Whether Gemma 3 1B accepts image input (card is ambiguous for the 1B size).
8. LFM Open License v1.0 terms (only the licence name was read, not the text).
9. How to pass `enable_thinking=False` through `SFTTrainer` when training Qwen3 / SmolLM3 (not documented in the pages read) - irrelevant for Qwen2.5.
10. Whether the llama.cpp Windows CPU release zip contains `llama-quantize.exe`, and the exact convert/quantise sub-commands of the `:full` Docker image.
11. Size of `ghcr.io/ggml-org/llama.cpp:server`; running it under an arbitrary non-root UID with a read-only root filesystem (not executed); Hub token handling for private repos with `-hf`.
12. Whether Ollama's OpenAI-compatible endpoint honours `response_format` of type `json_schema` (docs only say `response_format` / JSON mode are supported); whether Ollama runs cleanly as non-root (not documented).
13. `enum` support and property-order behaviour of llama.cpp's JSON-schema-to-grammar conversion (not covered in the section read).
14. Kaggle free GPU limits (GPU types, weekly quota, session length): the Kaggle docs page did not render for the fetcher.
15. Git LFS storage/bandwidth quotas on GitHub Free; Docker Hub limits (not checked).
16. Whether `llama-cpp-python` 0.3.38 ships prebuilt CPU wheels.
