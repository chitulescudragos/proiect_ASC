.globl main
.section .rodata
L0:
    .asciz "%d"
L1:
    .asciz "B(%d) = %s/%s\n"
L2:
    .asciz "Alegeți n între 0 și 100."
.bss
L3:
    .space 4
L4:
    .space 4
L5:
    .space 192
L6:
    .space 19392
L7:
    .space 192
L8:
    .space 465
L9:
    .space 464
L10:
    .space 1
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
    jne L25
    cmpl $100, L3
    ja L25
    movl $L5, %edi
    movl $1, L5
    movl L3, %ebx
    incl %ebx
L11:
    call L27
    decl %ebx
    jne L11
    movl $L5, %esi
    movl $L6, %edi
    movl $1, %ebx
L12:
    call L29
    addl $192, %edi
    incl %ebx
    movl L3, %eax
    incl %eax
    cmpl %eax, %ebx
    jbe L12
    cmpl $0, L3
    je L16
    movl $1, %esi
L13:
    movl %esi, %ebx
    imull $192, %ebx, %edi
    addl $L6, %edi
L14:
    subl $192, %edi
    xorl %edx, %edx
    movl $48, %ecx
L15:
    movl 192(%edi, %edx, 4), %eax
    sbbl %eax, (%edi, %edx, 4)
    incl %edx
    loop L15
    call L27
    decl %ebx
    jne L14
    incl %esi
    cmpl L3, %esi
    jbe L13
L16:
    cmpl $1, L3
    je L18
    cmpl $0, L6 + 188
    jns L19
    movl $L6, %edi
    movl $48, %ecx
    clc
L17:
    movl $0, %eax
    sbbl (%edi), %eax
    stosl
    loop L17
L18:
    movb $1, L8
L19:
    movl $1, L7
    movl L3, %ebx
    incl %ebx
L20:
    cmpl $1, %ebx
    jbe L23
    movl %ebx, L4
    movl $L6, %esi
    movl $L5, %edi
    call L29
    movl %ebx, %eax
L21:
    testl %edx, %edx
    je L22
    movl %edx, %ecx
    xorl %edx, %edx
    divl %ecx
    movl %ecx, %eax
    jmp L21
L22:
    movl %eax, %ebx
    movl %esi, %edi
    call L29
    movl L4, %eax
    xorl %edx, %edx
    divl %ebx
    movl %eax, %ebx
    movl $L7, %edi
    call L27
    movl L4, %ebx
    decl %ebx
    jmp L20
L23:
    movl $L7, %esi
    movl $L10, %edi
    call L31
    movl %eax, %ebx
    movl $L6, %esi
    movl $L9, %edi
    call L31
    cmpb $0, L8
    je L24
    decl %eax
    movb $45, (%eax)
L24:
    pushl %ebx
    pushl %eax
    pushl L3
    pushl $L1
    call printf
    addl $16, %esp
    xorl %eax, %eax
    jmp L26
L25:
    subl $12, %esp
    pushl $L2
    call puts
    addl $16, %esp
    movl $1, %eax
L26:
    popl %edi
    popl %esi
    popl %ebx
    ret
L27:
    pushl %edi
    pushl %esi
    xorl %esi, %esi
    movl $48, %ecx
L28:
    movl (%edi), %eax
    mull %ebx
    addl %esi, %eax
    adcl $0, %edx
    movl %edx, %esi
    stosl
    loop L28
    popl %esi
    popl %edi
    ret
L29:
    xorl %edx, %edx
    movl $48, %ecx
L30:
    movl -4(%esi, %ecx, 4), %eax
    divl %ebx
    movl %eax, -4(%edi, %ecx, 4)
    loop L30
    ret
L31:
    pushl %ebx
    pushl %edi
    pushl %ebp
    movl %edi, %ebp
    movl $10, %ebx
L32:
    movl %esi, %edi
    call L29
    addb $48, %dl
    decl %ebp
    movb %dl, (%ebp)
    movl $48, %ecx
    xorl %eax, %eax
    repe scasl
    jne L32
    movl %ebp, %eax
    popl %ebp
    popl %edi
    popl %ebx
    ret
