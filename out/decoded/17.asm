.globl main
.data
L0:
    .long 5
.bss
L1:
    .space 4
.text
main:
    movl $0, %ecx
    movl $0, L1
L2:
    cmpl L0, %ecx
    jge L3
    addl %ecx, L1
    incl %ecx
    jmp L2
L3:
    movl $1, %eax
    movl $0, %ebx
    int $128
