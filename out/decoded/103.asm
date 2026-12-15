.globl factorial
.globl main
.section .rodata
L0:
    .asciz "%ld"
L1:
    .asciz "%lu\n"
L2:
    .asciz "Se cere 0 <= n <= 12."
.bss
L3:
    .space 4
.text
factorial:
    pushl %ebp
    movl %esp, %ebp
    movl 8(%ebp), %eax
    testl %eax, %eax
    je L4
    decl %eax
    subl $4, %esp
    pushl %eax
    call factorial
    imull 8(%ebp), %eax
    leave
    ret
L4:
    movl $1, %eax
    leave
    ret
main:
    pushl %ebp
    movl %esp, %ebp
    pushl $L3
    pushl $L0
    call scanf
    addl $8, %esp
    cmpl $1, %eax
    jne L5
    cmpl $12, L3
    ja L5
    subl $4, %esp
    pushl L3
    call factorial
    addl $8, %esp
    pushl %eax
    pushl $L1
    call printf
    xorl %eax, %eax
    leave
    ret
L5:
    subl $4, %esp
    pushl $L2
    call puts
    movl $1, %eax
    leave
    ret
