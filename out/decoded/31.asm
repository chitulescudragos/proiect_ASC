.globl main
.data
L0:
    .asciz "ABC 123"
.bss
L1:
    .space 8
.text
main:
    xorl %eax, %eax
    movl $7, %ecx
    jecxz L3
L2:
    movb L0 - 1(%ecx), %dl
    movb %dl, L1(%eax)
    incl %eax
    loop L2
L3:
    movb $0, L1(%eax)
    subl $8, %esp
    pushl $L1
    call puts
    addl $12, %esp
    xorl %eax, %eax
    ret
