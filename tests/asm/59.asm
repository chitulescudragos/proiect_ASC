.section .rodata
format:     .asciz "%u\n"

.text
.globl main
main:
    movl $0, %eax
    movb $9, %ah
    movb $14, %al

rezultat:
    subl $4, %esp
    pushl %eax
    pushl $format
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
