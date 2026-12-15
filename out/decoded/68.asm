.globl main
.section .rodata
L0:
    .asciz "%d"
L1:
    .asciz "B(%d) = %d/%d\n"
L2:
    .asciz "Alegeți n între 0 și 17."
.bss
L3:
    .space 4
L4:
    .space 72
.text
main:
    pushl %ebx
    pushl %esi
    pushl %edi
    subl $8, %esp
    pushl $L3
    pushl $L0
    call scanf
    addl $16, %esp
    cmpl $1, %eax
    jne L11
    cmpl $17, L3
    ja L11
    xorl %esi, %esi
L5:
    movl $12252240, %eax
    xorl %edx, %edx
    leal 1(%esi), %ecx
    divl %ecx
    movl %eax, L4(, %esi, 4)
    movl %esi, %ecx
    jecxz L7
L6:
    movl L4 - 4(, %ecx, 4), %eax
    subl L4(, %ecx, 4), %eax
    imull %ecx, %eax
    movl %eax, L4 - 4(, %ecx, 4)
    loop L6
L7:
    incl %esi
    cmpl L3, %esi
    jbe L5
    movl L4, %edi
    cmpl $1, L3
    jne L8
    negl %edi
L8:
    movl %edi, %eax
    testl %eax, %eax
    jns L9
    negl %eax
L9:
    movl $12252240, %ecx
L10:
    xorl %edx, %edx
    divl %ecx
    movl %ecx, %eax
    movl %edx, %ecx
    testl %ecx, %ecx
    jne L10
    movl %eax, %ebx
    movl $12252240, %eax
    xorl %edx, %edx
    divl %ebx
    pushl %eax
    movl %edi, %eax
    cltd
    idivl %ebx
    pushl %eax
    pushl L3
    pushl $L1
    call printf
    addl $16, %esp
    xorl %eax, %eax
    jmp L12
L11:
    subl $12, %esp
    pushl $L2
    call puts
    addl $16, %esp
    movl $1, %eax
L12:
    popl %edi
    popl %esi
    popl %ebx
    ret
