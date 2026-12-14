.section .rodata
format: .asciz "0x%08x\n"

.text
.globl main
main:
    pushl %ebx

    movl $0xabcd1234, %eax
    movl $0x5678ef90, %ebx

    movl %eax, %ecx
    andl $0xffff0000, %ecx
    movl %ebx, %edx
    andl $0x0000ffff, %edx
    addl %edx, %ecx

rezultat:
    pushl %ecx
    pushl $format
    call printf
    addl $8, %esp
    popl %ebx

    xorl %eax, %eax
    ret
