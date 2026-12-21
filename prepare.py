from huggingface_hub import snapshot_download

for folder, repo, revision in [
    ("qwen4b", "mlx-community/Qwen3-4B-Instruct-2507-4bit", "50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b"),
    ("qwen25", "mlx-community/Qwen2.5-1.5B-Instruct-4bit", "8b403126fc14f14cfc99bb4cfa72ecbc129ea677"),
]:
    snapshot_download(repo, revision=revision, local_dir="models/" + folder)
