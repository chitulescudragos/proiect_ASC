.globl main
.section .rodata
L0:
    .asciz "negativ"
L1:
    .asciz "zero"
L2:
    .asciz "pozitiv"
.data
L3:
    .long -17
.text
main:
    movl L3, %eax
    testl %eax, %eax
    js L4
    je L5
    movl $L2, %edx
    jmp L6
L4:
    movl $L0, %edx
    jmp L6
L5:
    movl $L1, %edx
L6:
    subl $8, %esp
    pushl %edx
    call puts
    addl $12, %esp
    xorl %eax, %eax
    ret
