.globl main
.section .rodata
L0:
    .asciz "Suma = %lld, cât = %d, rest = %d\n"
L1:
    .asciz "Vectorul gol nu are medie."
.data
L2:
    .long 14, -3, 5, 6, 1
.text
main:
    pushl %esi
    pushl %edi
    movl $5, %ecx
    testl %ecx, %ecx
    je L4
    xorl %esi, %esi
    xorl %edi, %edi
L3:
    decl %ecx
    movl L2(, %ecx, 4), %eax
    cltd
    addl %eax, %esi
    adcl %edx, %edi
    testl %ecx, %ecx
    jne L3
    movl %esi, %eax
    movl %edi, %edx
    movl $5, %ecx
    idivl %ecx
    pushl %edx
    pushl %eax
    pushl %edi
    pushl %esi
    pushl $L0
    call printf
    addl $20, %esp
    xorl %eax, %eax
    jmp L5
L4:
    pushl $L1
    call puts
    addl $4, %esp
    movl $1, %eax
L5:
    popl %edi
    popl %esi
    ret
