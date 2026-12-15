.globl main
.globl perfect
.section .rodata
L0:
    .asciz "perfect(%ld) = %d\n"
.data
L1:
    .long 28
.text
perfect:
    pushl %ebp
    movl %esp, %ebp
    pushl %ebx
    pushl %esi
    xorl %eax, %eax
    movl 8(%ebp), %esi
    cmpl $2, %esi
    jl L5
    shrl $1, %esi
    xorl %ebx, %ebx
    movl $1, %ecx
L2:
    movl 8(%ebp), %eax
    xorl %edx, %edx
    divl %ecx
    testl %edx, %edx
    jne L3
    addl %ecx, %ebx
    cmpl 8(%ebp), %ebx
    ja L4
L3:
    incl %ecx
    cmpl %esi, %ecx
    jbe L2
L4:
    xorl %eax, %eax
    cmpl 8(%ebp), %ebx
    sete %al
L5:
    popl %esi
    popl %ebx
    leave
    ret
main:
    pushl %ebp
    movl %esp, %ebp
    subl $4, %esp
    pushl L1
    call perfect
    subl $4, %esp
    pushl %eax
    pushl L1
    pushl $L0
    call printf
    xorl %eax, %eax
    leave
    ret
