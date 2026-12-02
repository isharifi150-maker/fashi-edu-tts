import modal
import subprocess

app = modal.App("fasih-gpu-smoke")
@app.function(image=modal.Image.debian_slim(python_version="3.11"),
              gpu="T4", cpu=1.0, memory=1024, timeout=30,
              startup_timeout=60, max_containers=1, min_containers=0,
              scaledown_window=2, retries=0)
def check_gpu():
    result = subprocess.check_output(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], text=True, timeout=10).strip()
    assert "T4" in result, "Unexpected GPU"
    print("MODAL_GPU_OK", result, flush=True)
    return result

@app.local_entrypoint()
def main():
    print(check_gpu.remote())
