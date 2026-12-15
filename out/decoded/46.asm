.globl main
.section .rodata
L0:
    .asciz "0x%08x\n"
.text
main:
    pushl %ebx
    movl $2882343476, %eax
    movl $1450766224, %ebx
    movl %eax, %ecx
    andl $4294901760, %ecx
    movl %ebx, %edx
    andl $65535, %edx
    addl %edx, %ecx
    pushl %ecx
    pushl $L0
    call printf
    addl $8, %esp
    popl %ebx
    xorl %eax, %eax
    ret
