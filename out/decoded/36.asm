.globl main
.section .rodata
L0:
    .asciz "0x%08x\n"
.text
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
    pushl %eax
    pushl $L0
    call printf
    addl $8, %esp
    popl %ebx
    xorl %eax, %eax
    ret
