.data
n:          .long 16

.section .rodata
format:     .asciz "%llu\n"

.text
.globl main
main:
    movl n, %eax
    movl %eax, %ecx
    movl $1, %eax
    xorl %edx, %edx

compara:
    cmpl %ecx, %eax
    ja rezultat
    shll $1, %eax
    jnc compara
    movl $1, %edx

rezultat:
    pushl %edx
    pushl %eax
    pushl $format
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
