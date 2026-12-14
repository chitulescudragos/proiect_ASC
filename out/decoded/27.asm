.data
a:
    .long 8
b:
    .long -3
c:
    .long 5
format:
    .asciz "%d\n"
.bss
min:
    .space 4
.text
.globl main
main:
    movl a, %eax
    cmpl b, %eax
    jle compara_c
    movl b, %eax
compara_c:
    cmpl c, %eax
    jle salveaza
    movl c, %eax
salveaza:
    movl %eax, min
rezultat:
    subl $4, %esp
    pushl min
    pushl $format
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
