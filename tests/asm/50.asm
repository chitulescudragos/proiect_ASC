.section .rodata
scara:      .long 479001600
miliard:    .long 1000000000
format:     .asciz "%u.%09u\n"

.text
.globl main
main:
    pushl %ebx
    pushl %esi

    movl $1, %eax
    movl %eax, %ebx
    movl scara, %eax
    movl %eax, %esi
    movl $1, %ecx

termen:
    mull %ebx
    divl %ecx
    addl %eax, %esi
    incl %ecx
    cmpl $12, %ecx
    jbe termen

    movl %esi, %eax
    popl %esi
    popl %ebx

rezultat:
    xorl %edx, %edx
    divl scara
    movl %eax, %ecx

    movl %edx, %eax
    mull miliard
    divl scara

    pushl %eax
    pushl %ecx
    pushl $format
    call printf
    addl $12, %esp

    xorl %eax, %eax
    ret
