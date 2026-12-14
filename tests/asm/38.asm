.section .rodata
format: .asciz "0x%08x\n"

.text
.globl main
main:
    pushl %ebx

    movl $0x3c, %eax
    movl $0x5a, %ebx

    movl %ebx, %edx
    notl %edx
    orl %eax, %edx

    notl %eax
    orl %ebx, %eax
    andl %edx, %eax

rezultat:
    pushl %eax
    pushl $format
    call printf
    addl $8, %esp
    popl %ebx

    xorl %eax, %eax
    ret
