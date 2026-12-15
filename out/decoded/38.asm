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
    orl %eax, %edx
    notl %eax
    orl %ebx, %eax
    andl %edx, %eax
    pushl %eax
    pushl $L0
    call printf
    addl $8, %esp
    popl %ebx
    xorl %eax, %eax
    ret
