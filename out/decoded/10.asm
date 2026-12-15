.globl main
.section .rodata
L0:
    .asciz "suma = %d, diferenta = %d, produsul = %lld, catul = %d, restul = %d\n"
.data
L1:
    .long 30
L2:
    .long 7
.bss
L3:
    .space 4
L4:
    .space 4
L5:
    .space 8
L6:
    .space 4
L7:
    .space 4
.text
main:
    movl L1, %eax
    addl L2, %eax
    movl %eax, L3
    movl L1, %eax
    subl L2, %eax
    movl %eax, L4
    movl L1, %eax
    imull L2
    movl %eax, L5
    movl %edx, L5 + 4
    movl L1, %eax
    cltd
    idivl L2
    movl %eax, L6
    movl %edx, L7
    pushl L7
    pushl L6
    pushl L5 + 4
    pushl L5
    pushl L4
    pushl L3
    pushl $L0
    call printf
    addl $28, %esp
    xorl %eax, %eax
    ret
