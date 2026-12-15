.globl main
.section .rodata
L0:
    .asciz "%d\n"
.text
main:
    pushl %ebx
    movl $-12, %eax
    movl $7, %ebx
    cmpl %ebx, %eax
    setl %dl
    movzbl %dl, %edx
    negl %edx
    movl %eax, %ecx
    xorl %ebx, %ecx
    andl %edx, %ecx
    xorl %ecx, %eax
    pushl %eax
    pushl $L0
    call printf
    addl $8, %esp
    popl %ebx
    xorl %eax, %eax
    ret
