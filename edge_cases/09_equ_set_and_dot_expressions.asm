.equ A, 12
.equ B, 20
.set C_SHIFTED, ((A + B) * 4) >> 1
.set D_MASK, ((1 << 5) | 0x0f) & 0xff
E_XOR = (A ^ B) + (D_MASK % 7)

.section .rodata
msg:    .asciz "Expresii simbolice si contor de locatie!\n"
LEN = . - msg - 1

.data
vec:    .long 10, 20, 30, 40, 50, 60, 70, 80
N = (. - vec) / 4
.equ VEC_BYTES, N * 4

.bss
scratch: .space C_SHIFTED + VEC_BYTES

.text
.globl main
main:
    movl $LEN, %eax
    movl $N, %ebx
    movl $C_SHIFTED, %ecx
    movl $D_MASK, %edx
    movl $E_XOR, %esi

    addl $(((A + B) * 4) >> 1), %eax
    movl vec+((N - 1) * 4), %edi
    movl %edi, scratch

    movl $1, %eax
    xorl %ebx, %ebx
    int  $0x80
