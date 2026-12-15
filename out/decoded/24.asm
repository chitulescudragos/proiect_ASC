.globl main
.bss
L0:
    .space 12
.text
main:
    xorl %esi, %esi
L1:
    movl $3, %eax
    xorl %ebx, %ebx
    leal L0(%esi), %ecx
    movl $12, %edx
    subl %esi, %edx
    int $128
    cmpl $-4, %eax
    je L1
    testl %eax, %eax
    js L5
    je L2
    addl %eax, %esi
    cmpl $12, %esi
    jb L1
L2:
    movl $L0, %ecx
    movl %esi, %edx
    testl %edx, %edx
    je L4
L3:
    movl $4, %eax
    movl $1, %ebx
    int $128
    cmpl $-4, %eax
    je L3
    testl %eax, %eax
    jle L5
    addl %eax, %ecx
    subl %eax, %edx
    jne L3
L4:
    xorl %ebx, %ebx
    jmp L6
L5:
    movl $1, %ebx
L6:
    movl $1, %eax
    int $128
