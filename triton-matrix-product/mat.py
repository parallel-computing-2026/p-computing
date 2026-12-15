import sys

import torch
import triton
import triton.language as tl


def error(text: str) -> None:
    print(text)
    help()
    sys.exit(1)


def help() -> None:
    print("usage:\n mat.py matrix_size")


@triton.jit
def _matrix_multiplication_kernel(
    input_a_ptr: torch.Tensor,
    input_b_ptr: torch.Tensor,
    output_ptr: torch.Tensor,
    M: int,
    N: int,
    K: int,
    a_stride_row: int,
    a_stride_col: int,
    b_stride_row: int,
    b_stride_col: int,
    out_stride_row: int,
    out_stride_col: int,
    BLOCK_SIZE: tl.constexpr,
):
    """
    _matrix_multiplication_kernel implements a matrix multiplication kernel
    for a (BLOCK_SIZE, BLOCK_SIZE) block
    """

    # (row, col) block out of the grid
    pid_row = tl.program_id(0)
    pid_col = tl.program_id(1)

    # what rows and cols we are processing
    offsets_row = pid_row * BLOCK_SIZE + tl.arange(0, BLOCK_SIZE)
    offsets_col = pid_col * BLOCK_SIZE + tl.arange(0, BLOCK_SIZE)
    offsets_block = tl.arange(0, BLOCK_SIZE)

    # addresses of the elements we are currently processing
    a_ptrs = (
        input_a_ptr
        + offsets_row[:, None] * a_stride_row
        + offsets_block[None, :] * a_stride_col
    )
    b_ptrs = (
        input_b_ptr
        + offsets_block[:, None] * b_stride_row
        + offsets_col[None, :] * b_stride_col
    )

    acc = tl.zeros((BLOCK_SIZE, BLOCK_SIZE), dtype=tl.float32)
    for k in range(tl.cdiv(K, BLOCK_SIZE)):
        k_left = K - k * BLOCK_SIZE

        # load elements, mask everything out of bounds (does not fit in BLOCK_SIZE matrix exactly)
        a = tl.load(
            a_ptrs,
            mask=(offsets_row[:, None] < M) & (offsets_block[None, :] < k_left),
            other=0.0,
        )
        b = tl.load(
            b_ptrs,
            mask=(offsets_block[:, None] < k_left) & (offsets_col[None, :] < N),
            other=0.0,
        )

        acc += tl.dot(a, b)
        a_ptrs += BLOCK_SIZE * a_stride_col
        b_ptrs += BLOCK_SIZE * b_stride_row

    out_ptrs = (
        output_ptr
        + offsets_row[:, None] * out_stride_row
        + offsets_col[None, :] * out_stride_col
    )

    tl.store(
        out_ptrs,
        acc,
        mask=(offsets_row[:, None] < M) & (offsets_col[None, :] < N),
    )


BLOCK_SIZE: int = 64


def matrix_multiplication(input_a: torch.Tensor, input_b: torch.Tensor) -> torch.Tensor:
    """matrix_multiplication computes AxB using a Triton kernel"""
    M, K = input_a.shape
    _K, N = input_b.shape

    if K != _K:
        error(f"matrix size mismatch: {M}x{K} and {_K}x{N}")

    output = torch.empty((M, N), device="cuda", dtype=torch.float32)

    # one program per BLOCK_SIZE x BLOCK_SIZE tile of the output
    grid = (triton.cdiv(M, BLOCK_SIZE), triton.cdiv(N, BLOCK_SIZE))

    _matrix_multiplication_kernel[grid](
        input_a,
        input_b,
        output,
        M,
        N,
        K,
        input_a.stride(0),
        input_a.stride(1),
        input_b.stride(0),
        input_b.stride(1),
        output.stride(0),
        output.stride(1),
        BLOCK_SIZE=tl.constexpr(BLOCK_SIZE),
    )

    return output


def main(matrix_size: int) -> None:
    input_a = torch.randn(matrix_size, matrix_size, device="cuda")
    input_b = torch.randn(matrix_size, matrix_size, device="cuda")

    if matrix_size <= 1024:
        print(
            torch.allclose(
                matrix_multiplication(input_a, input_b), input_a @ input_b, atol=1e-2
            )
        )
    else:
        matrix_multiplication(input_a, input_b)


ARGUMENT_COUNT: int = 1

if __name__ == "__main__":
    if len(sys.argv[1:]) != ARGUMENT_COUNT:
        error(f"error: requires {ARGUMENT_COUNT} arguments, got {len(sys.argv[1:])}")

    try:
        size = int(sys.argv[1])
        if size <= 0:
            raise ValueError

    except ValueError:
        error(f"{sys.argv[1]} is not an valid integer that is greater than 1")
    else:
        main(size)
