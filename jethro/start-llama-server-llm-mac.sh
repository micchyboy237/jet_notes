# https://huggingface.co/mistralai/Ministral-3-3B-Instruct-2512
llama-server \
  --model /Users/jethroestrada/.cache/llama.cpp/llm_models/mistralai_Ministral-3-3B-Instruct-2512-Q4_K_M.gguf \
  --mmproj /Users/jethroestrada/.cache/llama.cpp/llm_models/mmproj-mistralai_Ministral-3-3B-Instruct-2512-f16.gguf \
  --ctx-size 4096 \
  --n-gpu-layers all \
  --flash-attn on \
  --batch-size 1024 \
  --ubatch-size 512 \
  --mlock \
  --host 0.0.0.0 \
  --port 8080 \
  --no-mmap \
  --cont-batching \
  --cache-type-k q8_0 \
  --cache-type-v q8_0 \
  --jinja


# JA - EN Translator
llama-server \
  --model /Users/jethroestrada/.cache/llama.cpp/llm_models/mistralai_Ministral-3-3B-Instruct-2512-Q4_K_M.gguf \
  --ctx-size 4096 \
  --n-gpu-layers all \
  --flash-attn on \
  --batch-size 1024 \
  --ubatch-size 512 \
  --mlock \
  --host 0.0.0.0 \
  --port 8080 \
  --no-mmap \
  --cont-batching \
  --cache-type-k q8_0 \
  --cache-type-v q8_0 \
  --jinja


# Don't use these settings, too slow
llama-server \
  --model /Users/jethroestrada/.cache/llama.cpp/llm_models/mistralai_Ministral-3-3B-Instruct-2512-Q4_K_M.gguf \
  --chat-template-file /Users/jethroestrada/Desktop/External_Projects/Jet_Windows_Workspace/jinja_templates/ministral-3b-instruct.jinja \
  --jinja \
  --ctx-size 4096 \
  --n-gpu-layers all \
  --flash-attn on \
  --batch-size 1024 \
  --ubatch-size 512 \
  --mlock \
  --host 0.0.0.0 \
  --port 8080 \
  --no-mmap \
  --cont-batching \
  --cache-type-k q8_0 \
  --cache-type-v q8_0


# https://huggingface.co/dphn/dolphin-2_6-phi-2
llama-server \
  -m "/Users/jethroestrada/.cache/llama.cpp/llm_models/nsfw/dolphin-2_6-phi-2.Q4_K_M.gguf" \
  -ngl all \
  -c 4096 \
  -b 1024 \
  -ub 512 \
  --cont-batching \
  --cache-prompt \
  -fa auto \
  --mlock \
  --jinja \
  --host 0.0.0.0 \
  --port 8080


# https://huggingface.co/Qwen/Qwen3.5-2B
llama-server \
  -m ~/.cache/llama.cpp/llm_models/Qwen3.5-2B-Q4_K_M.gguf \
  -ngl 99 \
  -c 12288 \
  -b 512 \
  -ub 256 \
  --flash-attn on \
  --cont-batching \
  --cache-type-k q8_0 \
  --cache-type-v q8_0 \
  --cache-prompt \
  --mlock \
  --no-mmap \
  --jinja \
  --host 0.0.0.0 \
  --port 8080


# https://huggingface.co/HauhauCS/Qwen3.5-2B-Uncensored-HauhauCS-Aggressive
# -c 12288 \   # ← Good starting point for 16GB / safe for 8GB
# -b 512 \     # Smaller batch on M1
# --mlock \    # Important on Apple Silicon
llama-server \
  --alias qwen3.5-uncensored:2b \
  --tags llm \
  --model /Users/jethroestrada/.cache/llama_cpp/Qwen3.5-2B-Uncensored-HauhauCS-Aggressive-Q4_K_M.gguf \
  --mmproj /Users/jethroestrada/.cache/llama_cpp/mmproj-Qwen3.5-2B-Uncensored-HauhauCS-Aggressive-f16.gguf \
  -ngl 99 \
  -c 12288 \
  -b 512 \
  -ub 256 \
  --flash-attn on \
  --cont-batching \
  --cache-type-k q8_0 \
  --cache-type-v q8_0 \
  --cache-prompt \
  --image-max-tokens 1024 \
  --jinja \
  --host 0.0.0.0 \
  --port 9080

llama-server \
  --alias qwen3.5-uncensored:2b \
  --tags llm \
  --model /Users/jethroestrada/.cache/llama_cpp/Qwen3.5-2B-Uncensored-HauhauCS-Aggressive-Q4_K_M.gguf \
  --mmproj /Users/jethroestrada/.cache/llama_cpp/mmproj-Qwen3.5-2B-Uncensored-HauhauCS-Aggressive-f16.gguf \
  --host 0.0.0.0 \
  --port 8080 \
  -c 16384 \
  --n-gpu-layers 99 \
  --flash-attn on \
  -b 1024 \
  -ub 512 \
  --cache-type-k q8_0 \
  --cache-type-v q8_0 \
  --threads 4 \
  --threads-batch 4 \
  --cont-batching \
  --image-max-tokens 1024 \
  --jinja \
  --reasoning auto \
  -np 1


# https://huggingface.co/HauhauCS/Qwen3.5-4B-Uncensored-HauhauCS-Aggressive

llama-server \
  --alias qwen3.5-uncensored:4b \
  --tags llm \
  --model /Users/jethroestrada/.cache/llama_cpp/Qwen3.5-4B-Uncensored-HauhauCS-Aggressive-Q4_K_M.gguf \
  --mmproj /Users/jethroestrada/.cache/llama_cpp/mmproj-Qwen3.5-4B-Uncensored-HauhauCS-Aggressive-BF16.gguf \
  -ngl 99 \
  -c 12288 \
  -b 512 \
  -ub 256 \
  --flash-attn on \
  --cont-batching \
  --cache-type-k q8_0 \
  --cache-type-v q8_0 \
  --cache-prompt \
  --image-max-tokens 1024 \
  --jinja \
  --host 0.0.0.0 \
  --port 9080


# https://huggingface.co/Qwen/Qwen3.5-0.8B
llama-server \
  -m "/Users/jethroestrada/.cache/llama.cpp/llm_models/Qwen3.5-0.8B-Q4_K_M.gguf" \
  -ngl all \
  -c 12288 \
  -b 1024 \
  -ub 512 \
  --flash-attn on \
  --cont-batching \
  --cache-type-k q8_0 \
  --cache-type-v q8_0 \
  --cache-prompt \
  --mlock \
  --no-mmap \
  --jinja \
  --host 0.0.0.0 \
  --port 8080

llama-server \
  -m "/Users/jethroestrada/.cache/llama.cpp/llm_models/Qwen3.5-0.8B-Q4_K_M.gguf" \
  -ngl all \
  -c 8192 \
  -b 1024 \
  -ub 512 \
  --flash-attn on \
  --cont-batching \
  --cache-type-k q8_0 \
  --cache-type-v q8_0 \
  --cache-prompt \
  --mlock \
  --no-mmap \
  --jinja \
  --host 0.0.0.0 \
  --port 8080

# llama-server \
#   -m "/Users/jethroestrada/.cache/llama.cpp/llm_models/Qwen3.5-0.8B-Q4_K_M.gguf" \
#   -ngl 20 \
#   -c 4096 \
#   -b 256 \
#   -ub 128 \
#   --flash-attn on \
#   --cache-type-k q4_0 \
#   --cache-type-v q4_0 \
#   --cont-batching \
#   --host 0.0.0.0 \
#   --port 8080


# https://huggingface.co/HauhauCS/Qwen3.5-2B-Uncensored-HauhauCS-Aggressive



# https://huggingface.co/mradermacher/Gemma3-UNCENSORED-1B-GGUF
llama-server \
  -m "/Users/jethroestrada/.cache/llama.cpp/llm_models/nsfw/Gemma3-UNCENSORED-1B.Q4_K_M.gguf" \
  -ngl 99 \
  -c 8192 \
  -b 1024 \
  -ub 512 \
  --flash-attn on \
  --cont-batching \
  --cache-type-k q8_0 \
  --cache-type-v q8_0 \
  --cache-prompt \
  --mlock \
  --no-mmap \
  --jinja \
  --host 0.0.0.0 \
  --port 8080
