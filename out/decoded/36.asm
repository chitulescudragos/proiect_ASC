.section .rodata
format:
    .asciz "0x%08x\n"
.text
.globl main
main:
    pushl %ebx
    movl $60, %eax
    movl $90, %ebx
    movl %ebx, %edx
    notl %edx
    andl %eax, %edx
    notl %eax
    andl %ebx, %eax
    orl %edx, %eax
rezultat:
    pushl %eax
    pushl $format
    call printf
    addl $8, %esp
    popl %ebx
    xorl %eax, %eax
    ret
