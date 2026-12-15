.globl main
.section .rodata
L0:
    .asciz "%lld"
L1:
    .asciz "PRIM"
L2:
    .asciz "NEPRIM"
.bss
L3:
    .space 8
.text
main:
    pushl %ebx
    pushl $L3
    pushl $L0
    call scanf
    addl $8, %esp
    cmpl $1, %eax
    jne L8
    cmpl $0, L3 + 4
    jne L8
    cmpl $2, L3
    jb L6
    movl $2, %ebx
L4:
    movl L3, %eax
    xorl %edx, %edx
    divl %ebx
    cmpl %eax, %ebx
    ja L5
    testl %edx, %edx
    je L6
    incl %ebx
    jmp L4
L5:
    movl $L1, %eax
    jmp L7
L6:
    movl $L2, %eax
L7:
    subl $4, %esp
    pushl %eax
    call puts
    addl $8, %esp
    xorl %eax, %eax
    popl %ebx
    ret
L8:
    movl $1, %eax
    popl %ebx
    ret
