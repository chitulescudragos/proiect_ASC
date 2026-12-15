.globl main
.text
main:
    movl $5, %eax
    movl $-3, %ebx
    cmpl %ebx, %eax
    movl $0, %ecx
    jl L0
    movl $1, %ecx
L0:
    movl $0, %edx
    jb L1
    movl $1, %edx
L1:
    movl $1, %eax
    movl $0, %ebx
    int $128
