.globl main
.section .rodata
L0:
    .asciz "%llu\n"
L1:
    .asciz "Introduceți un întreg între 0 și 93."
.text
main:
    pushl %ebx
    pushl %esi
    pushl %edi
    xorl %esi, %esi
L2:
    call getchar
    cmpl $32, %eax
    je L2
    cmpl $9, %eax
    je L2
    cmpl $43, %eax
    jne L3
    call getchar
L3:
    subl $48, %eax
    cmpl $9, %eax
    ja L10
L4:
    imull $10, %esi
    addl %eax, %esi
    cmpl $93, %esi
    ja L10
    call getchar
    subl $48, %eax
    cmpl $9, %eax
    jbe L4
    addl $48, %eax
L5:
    cmpl $10, %eax
    je L7
    cmpl $-1, %eax
    je L7
    cmpl $32, %eax
    je L6
    cmpl $9, %eax
    je L6
    cmpl $13, %eax
    jne L10
L6:
    call getchar
    jmp L5
L7:
    xorl %eax, %eax
    xorl %edx, %edx
    testl %esi, %esi
    je L9
    incl %eax
    xorl %edi, %edi
    xorl %ebx, %ebx
    decl %esi
    je L9
L8:
    addl %eax, %edi
    adcl %edx, %ebx
    xchgl %eax, %edi
    xchgl %edx, %ebx
    decl %esi
    jne L8
L9:
    subl $4, %esp
    pushl %edx
    pushl %eax
    pushl $L0
    call printf
    addl $16, %esp
    xorl %eax, %eax
    jmp L11
L10:
    subl $12, %esp
    pushl $L1
    call puts
    addl $16, %esp
    movl $1, %eax
L11:
    popl %edi
    popl %esi
    popl %ebx
    ret
