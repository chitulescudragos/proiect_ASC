.globl perfect
.globl main
.section .rodata
L0:
    .asciz "%ld"
L1:
    .asciz "%ld\n"
L2:
    .asciz "Date invalide sau memorie insuficientă."
.bss
L3:
    .space 4
.text
perfect:
    pushl %ebp
    movl %esp, %ebp
    pushl %ebx
    cmpl $2, 8(%ebp)
    jl L7
    movl $1, %ebx
    movl $2, %ecx
L4:
    movl 8(%ebp), %eax
    xorl %edx, %edx
    divl %ecx
    cmpl %ecx, %eax
    jb L6
    testl %edx, %edx
    jne L5
    addl %ecx, %ebx
    cmpl %ecx, %eax
    je L6
    addl %eax, %ebx
    cmpl 8(%ebp), %ebx
    ja L7
L5:
    incl %ecx
    jmp L4
L6:
    xorl %eax, %eax
    cmpl 8(%ebp), %ebx
    sete %al
    jmp L8
L7:
    xorl %eax, %eax
L8:
    popl %ebx
    leave
    ret
main:
    pushl %ebp
    movl %esp, %ebp
    pushl %ebx
    pushl %esi
    pushl %edi
    subl $4, %esp
    xorl %ebx, %ebx
    pushl $L3
    pushl $L0
    call scanf
    addl $8, %esp
    cmpl $1, %eax
    jne L13
    cmpl $0, L3
    jl L13
    je L11
    pushl $4
    pushl L3
    call calloc
    addl $8, %esp
    testl %eax, %eax
    je L13
    movl %eax, %esi
    xorl %edi, %edi
L9:
    leal (%esi, %edi, 4), %eax
    pushl %eax
    pushl $L0
    call scanf
    addl $8, %esp
    cmpl $1, %eax
    jne L12
    incl %edi
    cmpl L3, %edi
    jl L9
    xorl %edi, %edi
L10:
    subl $4, %esp
    pushl (%esi, %edi, 4)
    call perfect
    addl $8, %esp
    addl %eax, %ebx
    incl %edi
    cmpl L3, %edi
    jl L10
    subl $4, %esp
    pushl %esi
    call free
    addl $8, %esp
L11:
    pushl %ebx
    pushl $L1
    call printf
    addl $8, %esp
    xorl %eax, %eax
    jmp L14
L12:
    subl $4, %esp
    pushl %esi
    call free
    addl $8, %esp
L13:
    subl $4, %esp
    pushl $L2
    call puts
    addl $8, %esp
    movl $1, %eax
L14:
    addl $4, %esp
    popl %edi
    popl %esi
    popl %ebx
    leave
    ret
