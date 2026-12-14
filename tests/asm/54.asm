.data
n:          .long 0b10110100

.section .rodata
format:     .asciz "%u\n"

.text
.globl main
main:
    movl n, %eax
    xorl %ecx, %ecx
    testl %eax, %eax
    jz rezultat

sterge_un_bit:
    leal -1(%eax), %edx
    incl %ecx
    andl %edx, %eax
    jnz sterge_un_bit

rezultat:
    subl $4, %esp
    pushl %ecx
    pushl $format
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
