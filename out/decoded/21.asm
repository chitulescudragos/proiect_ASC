.globl main
.data
L0:
    .long 5
L1:
    .long 10, 20, 30, 40, 50
.text
main:
    leal L1, %edi
    movl L0, %ecx
    jecxz L3
L2:
    movl L0, %eax
    subl %ecx, %eax
    movl (%edi, %eax, 4), %edx
    loop L2
L3:
    movl $1, %eax
    movl $0, %ebx
    int $128
