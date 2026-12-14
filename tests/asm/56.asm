.data
n:          .long 0b1101111011

.section .rodata
format:     .asciz "%u\n"

.text
.globl main
main:
    movl n, %eax
    xorl %ecx, %ecx
    testl %eax, %eax
    jz rezultat

scurteaza_grupurile:
    movl %eax, %edx
    shrl $1, %edx
    incl %ecx
    andl %edx, %eax
    jnz scurteaza_grupurile

rezultat:
    subl $4, %esp
    pushl %ecx
    pushl $format
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
