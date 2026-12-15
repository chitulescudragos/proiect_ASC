.globl main
.section .rodata
L0:
    .asciz "%d\n"
.data
L1:
    .long -10, -2, 0, 8, 23, 38, 51
L2:
    .long 23
.text
main:
    pushl %esi
    movl L2, %esi
    xorl %ecx, %ecx
    movl $7, %edx
L3:
    cmpl %edx, %ecx
    jae L5
    movl %edx, %eax
    subl %ecx, %eax
    shrl $1, %eax
    addl %ecx, %eax
    cmpl L1(, %eax, 4), %esi
    je L6
    jl L4
    leal 1(%eax), %ecx
    jmp L3
L4:
    movl %eax, %edx
    jmp L3
L5:
    movl $-1, %eax
L6:
    pushl %eax
    pushl $L0
    call printf
    addl $8, %esp
    popl %esi
    xorl %eax, %eax
    ret
