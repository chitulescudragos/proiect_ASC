.globl main
.section .rodata
L0:
    .asciz "%llu\n"
.data
L1:
    .long 16
.text
main:
    movl L1, %eax
    movl %eax, %ecx
    movl $1, %eax
    xorl %edx, %edx
L2:
    cmpl %ecx, %eax
    ja L3
    shll $1, %eax
    jae L2
    movl $1, %edx
L3:
    pushl %edx
    pushl %eax
    pushl $L0
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
