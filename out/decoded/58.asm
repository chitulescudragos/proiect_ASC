.globl main
.section .rodata
L0:
    .asciz "%u -%u\n"
L1:
    .asciz "Orice întreg nenul divide 0."
.data
L2:
    .long -36
.text
main:
    pushl %ebx
    pushl %esi
    pushl %edi
    movl L2, %esi
    testl %esi, %esi
    je L7
    jns L3
    negl %esi
L3:
    movl $1, %ebx
    subl $4, %esp
L4:
    movl %esi, %eax
    xorl %edx, %edx
    divl %ebx
    cmpl %eax, %ebx
    ja L6
    testl %edx, %edx
    jne L5
    movl %eax, %edi
    pushl %ebx
    pushl %ebx
    pushl $L0
    call printf
    addl $12, %esp
    cmpl %ebx, %edi
    je L6
    pushl %edi
    pushl %edi
    pushl $L0
    call printf
    addl $12, %esp
L5:
    incl %ebx
    jmp L4
L6:
    addl $4, %esp
    jmp L8
L7:
    subl $12, %esp
    pushl $L1
    call puts
    addl $16, %esp
L8:
    popl %edi
    popl %esi
    popl %ebx
    xorl %eax, %eax
    ret
