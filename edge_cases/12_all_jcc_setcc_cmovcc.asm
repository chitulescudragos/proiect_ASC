.text
.globl main
main:
    movl $10, %eax
    movl $20, %ebx
    cmpl %ebx, %eax

    je   L01
L01: jz   L02
L02: jne  L03
L03: jnz  L04
L04: ja   L05
L05: jnbe L06
L06: jae  L07
L07: jnb  L08
L08: jnc  L09
L09: jb   L10
L10: jnae L11
L11: jc   L12
L12: jbe  L13
L13: jna  L14
L14: jg   L15
L15: jnle L16
L16: jge  L17
L17: jnl  L18
L18: jl   L19
L19: jnge L20
L20: jle  L21
L21: jng  L22
L22: js   L23
L23: jns  L24
L24: jo   L25
L25: jno  L26
L26: jp   L27
L27: jpe  L28
L28: jnp  L29
L29: jpo  L30
L30:
    cmpl %ebx, %eax
    sete  %al
    setne %bl
    seta  %cl
    setae %dl
    setb  %al
    setbe %bl
    setg  %cl
    setge %dl
    setl  %al
    setle %bl
    sets  %cl
    setns %dl
    seto  %al
    setno %bl
    setp  %cl
    setnp %dl

    movl $100, %ecx
    movl $200, %edx
    movl $300, %esi
    movl $400, %edi
    cmpl %edx, %ecx
    cmove  %edx, %ecx
    cmovne %esi, %edx
    cmova  %edi, %esi
    cmovae %ecx, %edi
    cmovb  %edx, %ecx
    cmovbe %esi, %edx
    cmovg  %edi, %esi
    cmovge %ecx, %edi
    cmovl  %edx, %ecx
    cmovle %esi, %edx
    cmovs  %edi, %esi
    cmovns %ecx, %edi
    cmovo  %edx, %ecx
    cmovno %esi, %edx
    cmovp  %edi, %esi
    cmovnp %ecx, %edi

    movl $1, %eax
    xorl %ebx, %ebx
    int  $0x80
