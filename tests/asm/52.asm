.section .rodata
format:     .asciz "%d %d\n"

.text
.globl main
main:
    pushl %ebx
    movl $17, %eax
    movl $42, %ebx

schimb:
    xorl %ebx, %eax
    xorl %eax, %ebx
    xorl %ebx, %eax

rezultat:
    subl $12, %esp
    pushl %ebx
    pushl %eax
    pushl $format
    call printf
    addl $24, %esp
    popl %ebx
    xorl %eax, %eax
    ret
