"""Check a physical local GPU with --vulkan, or require PyTorch CUDA by default.

Local: uv run --isolated --with wgpu==0.33.0 training/check_gpu.py --vulkan
Colab: colab run --gpu T4 --timeout 180 training/check_gpu.py
"""

import sys
from array import array

SIZE = 128


def vulkan_product(x, y):
    from wgpu.utils import get_default_device
    from wgpu.utils.compute import compute_with_buffers

    info = get_default_device().adapter.info
    if info["backend_type"] != "Vulkan" or info["adapter_type"] not in (
        "IntegratedGPU", "DiscreteGPU"
    ):
        raise RuntimeError(f"Expected a hardware Vulkan GPU, got {info}")
    print("Vulkan device", info["device"])
    shader = """
    @group(0) @binding(0) var<storage, read> x: array<f32>;
    @group(0) @binding(1) var<storage, read> y: array<f32>;
    @group(0) @binding(2) var<storage, read_write> result: array<f32>;
    @compute @workgroup_size(8, 8)
    fn main(@builtin(global_invocation_id) id: vec3<u32>) {
        let n = WIDTH;
        var v = 0.0;
        for (var k = 0u; k < n; k++) {
            v += x[id.y * n + k] * y[k * n + id.x];
        }
        result[id.y * n + id.x] = v;
    }
    """.replace("WIDTH", f"{SIZE}u")
    buffers = compute_with_buffers(
        {0: x, 1: y}, {2: (SIZE * SIZE, "f")}, shader, n=(SIZE // 8, SIZE // 8, 1)
    )
    return list(buffers[2])


def cuda_product(x, y):
    import torch

    if not torch.cuda.is_available():
        raise RuntimeError("No CUDA device available to PyTorch")
    gpu = torch.cuda.get_device_properties(0)
    print(f"CUDA device {gpu.name}, {gpu.total_memory / 2**30:.1f} GiB")
    a, b = [
        torch.tensor(v, dtype=torch.float32, device="cuda").view(SIZE, SIZE)
        for v in (x, y)
    ]
    a.requires_grad_()
    result = a @ b
    result.sum().backward()
    expected_grad = b.sum(dim=1).expand_as(a)
    if not torch.equal(a.grad, expected_grad):
        raise RuntimeError("CUDA gradient check failed")
    print("CUDA backward pass verified")
    return result.detach().flatten().cpu().tolist()


if __name__ == "__main__":
    n = SIZE
    x = array("f", (i % 13 - 6 for i in range(n * n)))
    y = array("f", (i % 7 - 3 for i in range(n * n)))
    product = vulkan_product if "--vulkan" in sys.argv else cuda_product
    values = product(x, y)
    expected = [
        sum(x[row * n + k] * y[k * n + col] for k in range(n))
        for row in range(n) for col in range(n)
    ]
    if values != expected:
        raise RuntimeError("GPU result differs from CPU reference")
    print(f"PASS on {product.__name__}. All {n*n:,} matrix entries match the CPU.")
