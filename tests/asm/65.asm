.data
v:          .long -10, -2, 0, 8, 23, 38, 51
.equ n, (. - v) / 4
cautat:     .long 23

.section .rodata
format:     .asciz "%d\n"

.text
.globl main
main:
    pushl %esi
    movl cautat, %esi
    xorl %ecx, %ecx
    movl $n, %edx

cauta:
    cmpl %edx, %ecx
    jae absent
    movl %edx, %eax
    subl %ecx, %eax
    shrl $1, %eax
    addl %ecx, %eax

    cmpl v(,%eax,4), %esi
    je rezultat
    jl in_stanga
    leal 1(%eax), %ecx
    jmp cauta

in_stanga:
    movl %eax, %edx
    jmp cauta

absent:
    movl $-1, %eax

rezultat:
    pushl %eax
    pushl $format
    call printf
    addl $8, %esp
    popl %esi
    xorl %eax, %eax
    ret
