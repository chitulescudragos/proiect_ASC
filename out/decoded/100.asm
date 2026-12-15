.globl g
.globl f
.globl main
.section .rodata
L0:
    .asciz "%ld"
L1:
    .asciz "%ld\n"
L2:
    .asciz "Se cere -1073741825 <= x <= 1073741822."
.bss
L3:
    .space 4
.text
g:
    movl 4(%esp), %eax
    incl %eax
    ret
f:
    pushl %ebp
    movl %esp, %ebp
    subl $4, %esp
    pushl 8(%ebp)
    call g
    addl %eax, %eax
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
    jne L4
    cmpl $-1073741825, L3
    jl L4
    cmpl $1073741822, L3
    jg L4
    subl $4, %esp
    pushl L3
    call f
    addl $8, %esp
    pushl %eax
    pushl $L1
    call printf
    xorl %eax, %eax
    leave
    ret
L4:
    subl $4, %esp
    pushl $L2
    call puts
    movl $1, %eax
    leave
    ret
