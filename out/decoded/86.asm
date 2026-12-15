.globl main
.section .rodata
L0:
    .asciz "%ld %ld"
L1:
    .asciz "x = %ld, y = %ld\n"
.bss
L2:
    .space 4
L3:
    .space 4
.text
main:
    pushl $L3
    pushl $L2
    pushl $L0
    call scanf
    addl $12, %esp
    cmpl $2, %eax
    jne L4
    pushl L3
    pushl L2
    pushl $L1
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
L4:
    movl $1, %eax
    ret
