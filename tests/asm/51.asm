.data
x:          .long -17

.section .rodata
negativ:    .asciz "negativ"
zero:       .asciz "zero"
pozitiv:    .asciz "pozitiv"

.text
.globl main
main:
    movl x, %eax
    testl %eax, %eax
    js e_negativ
    jz e_zero

    movl $pozitiv, %edx
    jmp afiseaza

e_negativ:
    movl $negativ, %edx
    jmp afiseaza

e_zero:
    movl $zero, %edx

afiseaza:
    subl $8, %esp
    pushl %edx
    call puts
    addl $12, %esp
    xorl %eax, %eax
    ret
