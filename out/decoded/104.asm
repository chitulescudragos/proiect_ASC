.globl main
.globl fibonacci
.section .rodata
L0:
    .asciz "%ld"
L1:
    .asciz "Al %ld-lea termen din sirul lui Fibonacci este %lu.\n"
L2:
    .asciz "Se cere 0 <= n <= 47."
.bss
L3:
    .space 4
L4:
    .space 192
.text
fibonacci:
    pushl %ebp
    movl %esp, %ebp
    pushl %ebx
    pushl %esi
    movl 8(%ebp), %ebx
    movl %ebx, %eax
    cmpl $1, %ebx
    jbe L5
    movl L4(, %ebx, 4), %eax
    testl %eax, %eax
    jne L5
    leal -1(%ebx), %eax
    subl $12, %esp
    pushl %eax
    call fibonacci
    movl %eax, %esi
    decl (%esp)
    call fibonacci
    addl $16, %esp
    addl %esi, %eax
    movl %eax, L4(, %ebx, 4)
L5:
    popl %esi
    popl %ebx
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
    jne L6
    cmpl $47, L3
    ja L6
    subl $4, %esp
    pushl L3
    call fibonacci
    subl $4, %esp
    pushl %eax
    pushl L3
    pushl $L1
    call printf
    xorl %eax, %eax
    leave
    ret
L6:
    subl $4, %esp
    pushl $L2
    call puts
    movl $1, %eax
    leave
    ret
