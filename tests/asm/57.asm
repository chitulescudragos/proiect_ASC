.data
n:          .long 45

.section .rodata
da:         .asciz "DA"
nu:         .asciz "NU"

.text
.globl main
main:
    movl n, %eax
    xorl %edx, %edx

inverseaza:
    shrl $1, %eax
    rcll $1, %edx
    testl %eax, %eax
    jnz inverseaza

    movl $da, %ecx
    cmpl n, %edx
    je afiseaza
    movl $nu, %ecx

afiseaza:
    subl $8, %esp
    pushl %ecx
    call puts
    addl $12, %esp
    xorl %eax, %eax
    ret
